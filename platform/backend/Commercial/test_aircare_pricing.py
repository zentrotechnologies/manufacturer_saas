from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from pypdf import PdfReader
from rest_framework.test import APIClient

from core.models import Membership
from core.testing import licensed_manufacturer
from . import services
from .aircare_pricing import SCOPE_TEXT, offer_rows, summary
from .models import Document
from .serializers import DocumentInput


class RateTests(TestCase):
    def setUp(self):
        self.tenant = licensed_manufacturer(name='Aircare', slug='aircare', industry='Cooling')
        self.user = get_user_model().objects.create_user(username='sales-test')
        Membership.objects.create(user=self.user, manufacturer=self.tenant, role='admin')
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        self.base = '/api/Commercial/aircare/documents/'
        self.fan = dict(description='Unit', quantity='2', unit='NOS', unit_price='1134925', tax_percent='18',
                        aircare_details=dict(machine=True, model='AC-5', cmh='15000', flow='Axial',
                                             installation_rate='309500'))
        self.scope = dict(description='Wiring', quantity='1', unit='SET', aircare_details={'scope': 'client'})
        self.data = dict(kind='enquiry', subject='Plant', customer_name='Buyer', customer_email='buyer@example.com',
                         billing_address='Pune', payment_terms='Advance', delivery_terms='Site',
                         enquiry_details={'project': 'Foundry', 'priority': 'High', 'close_date': '2027-01-10'},
                         items=[self.fan, self.scope])

    def create(self):
        response = self.api.post(self.base, self.data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return Document.objects.get(pk=response.data['id'])

    def quotation(self):
        doc = self.create()
        services.transition(doc, self.user, 'submit')
        services.transition(doc, self.user, 'qualify')
        quote = services.convert(doc, self.user)
        quote.valid_until = timezone.localdate()
        quote.save()
        return quote

    def test_sqft_unit_is_aircare_only_and_survives_conversion(self):
        self.fan.update(description='Duct insulation', quantity='12.5', unit='Sqft',
                        unit_price='100', aircare_details={'installation_rate': '20'})
        quote = self.quotation()
        self.assertEqual(quote.total_amount, Decimal('1770.00'))
        response = self.api.get(f'{self.base}{quote.pk}/offer.pdf')
        pdf = PdfReader(BytesIO(b''.join(response.streaming_content)))
        self.assertIn('Sqft', pdf.pages[2].extract_text())
        for action in ('submit', 'approve', 'issue', 'accept'):
            services.transition(quote, self.user, action, 'Sample acceptance')
        self.assertEqual(services.convert(quote, self.user).items.get().unit, 'Sqft')
        from .serializers import LineInput
        line = dict(description='Duct insulation', quantity='1', unit='Sqft')
        serializer = LineInput(data=line, context={'tenant': SimpleNamespace(slug='barge-cranes')})
        self.assertFalse(serializer.is_valid())
        self.assertIn('unit', serializer.errors)

    def test_unlinked_external_service_on_eighth_line_round_trips(self):
        self.data['items'] = []
        quote = self.quotation()
        url = f'{self.base}{quote.pk}/'
        payload = dict(DocumentInput(quote).data, version=quote.version)
        payload['items'] = [self.fan] * 7 + [dict(self.scope, fulfilment_route='service'),
                                           dict(self.scope, fulfilment_route='purchased')]
        result = self.api.patch(url, payload, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        saved = self.api.get(url).data
        self.assertEqual([line['fulfilment_route'] for line in saved['items'][7:]], ['service', 'purchased'])
        self.assertEqual(saved['items'][7]['total_amount'], 0)
        self.assertEqual(Decimal(saved['total_amount']), 7 * Decimal('3408843'))
        quote.refresh_from_db()
        updated = dict(DocumentInput(quote).data, version=quote.version)
        self.assertEqual(updated['items'][7]['fulfilment_route'], 'service')
        self.assertEqual(self.api.patch(url, updated, format='json').status_code, 200)
        updated['version'] += 1
        updated['items'][7]['aircare_details']['scope'] = 'included'
        invalid = self.api.patch(url, updated, format='json')
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('Item 8', str(invalid.data))
        quote.refresh_from_db()
        self.assertEqual(quote.items.count(), 9)
        for action in ('submit', 'approve', 'issue', 'accept'):
            services.transition(quote, self.user, action, 'Sample acceptance')
        self.assertEqual(services.convert(quote, self.user).items.count(), 7)

    def test_rates_through_order(self):
        quote = self.quotation()
        self.assertEqual(quote.total_amount, Decimal('3408843'))
        items = DocumentInput(quote).data['items']
        prices = dict(summary(items))
        self.assertEqual(prices['Basic amount'], [2269850, 619000])
        self.assertEqual(prices['GST @ 18%'], [408573, 111420])
        for action in ('submit', 'approve', 'issue', 'accept'):
            services.transition(quote, self.user, action, 'Accepted by customer')
        order = services.convert(quote, self.user)
        self.assertEqual(order.total_amount, quote.total_amount)
        self.assertEqual(order.items.get().aircare_details['model'], 'AC-5')
        self.assertEqual(quote.items.count(), 2)
        order.delivery_date = order.customer_po_date = timezone.localdate()
        order.customer_po, order.shipping_address = 'P1', 'Pune'
        services.validate_submit(order)

    def test_pdf_and_email(self):
        from .emailing import render
        quote = self.quotation()
        for suffix in ['', '?download=1']:
            response = self.api.get(f'{self.base}{quote.pk}/offer.pdf{suffix}')
            pdf = PdfReader(BytesIO(b''.join(response.streaming_content)))
            text = ' '.join(' '.join(p.extract_text() for p in pdf.pages).split())
            for value in ('ANNEXURE - I', 'TECHNO-COMMERCIAL OFFER', 'AC-5', 'Axial', '15000',
                          '4,08,573', '1,11,420', '34,08,843', SCOPE_TEXT):
                self.assertIn(value, text)
        snapshot = dict(document=DocumentInput(quote).data, reference=quote.reference, revision=1,
                        subtotal=quote.subtotal, discount=0, tax=quote.tax_amount, total=quote.total_amount,
                        company=dict(slug='aircare', name='Aircare', legal_name='', address='', gstin='', email='', phone=''))
        html = render(SimpleNamespace(snapshot=snapshot))[1]
        self.assertIn(SCOPE_TEXT, html)
        self.assertIn('309500.00', html)

    def test_mixed_columns_rounding_scope_and_revision(self):
        self.fan.update(quantity='1.5', unit_price='10.01', discount_percent='10')
        self.fan['aircare_details']['installation_rate'] = '1.01'
        self.scope.update(unit_price='900', tax_percent='18')
        self.scope['aircare_details']['installation_rate'] = '500'
        quote = self.quotation()
        self.assertEqual(quote.items.last().total_amount, 0)
        self.assertEqual(quote.subtotal, Decimal('16.54'))
        self.assertEqual(quote.discount_amount, Decimal('1.65'))
        self.assertEqual(quote.tax_amount, Decimal('2.68'))
        quote.status = 'issued'
        quote.save()
        revised = services.convert(quote, self.user, revision=True)
        self.assertEqual(revised.total_amount, quote.total_amount)
        labels, rows, _ = offer_rows(DocumentInput(revised).data['items'], str)
        self.assertEqual(len(labels), 13)
        self.assertEqual(rows[1][1:4], ['', '', ''])

    def test_supply_only(self):
        self.fan['aircare_details'] = {'machine': False}
        quote = self.quotation()
        labels, _, _ = offer_rows(DocumentInput(quote).data['items'], str)
        self.assertEqual(labels, ['Sr. No.', 'Description / Specification', 'HSN / SAC Code', 'Qty', 'Unit',
                                  'Supply Rate', 'Supply Amount'])

    def test_rate_patch_and_pagination(self):
        doc = self.create()
        payload = DocumentInput(doc).data
        payload['items'][0]['aircare_details']['installation_rate'] = '1.50'
        url = f'{self.base}{doc.pk}/'
        response = self.api.patch(url, {**payload, 'version': doc.version}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Decimal(response.data['total_amount']), Decimal('2678426.54'))
        for item in payload['items']:
            item.pop('aircare_details')
        response = self.api.patch(url, {**payload, 'version': response.data['version']}, format='json')
        self.assertEqual(response.status_code, 400)
        self.data['items'] = []
        for _ in range(10):
            self.create()
        page = self.api.get(self.base, {'kind': 'enquiry', 'page': 2}).data
        self.assertEqual(page['count'], 11)
        self.assertEqual(page['results'][0]['id'], doc.pk)

    def test_compact_annexure_with_repeated_specifications(self):
        self.fan['specifications'] = self.fan['description'] = 'Evaporative cooling machine'
        duct = dict(self.fan, aircare_details={}, description='Insulated duct section',
                    specifications='Insulated  duct section ', unit='Sqft', quantity='12.5')
        self.data['items'] = [self.fan] + [duct] * 6 + [self.scope] * 4
        quote = self.quotation()
        response = self.api.get(f'{self.base}{quote.pk}/offer.pdf')
        pdf = PdfReader(BytesIO(b''.join(response.streaming_content)))
        self.assertEqual(len(pdf.pages), 6)
        text = ' '.join(pdf.pages[2].extract_text().split())
        self.assertEqual(text.count('Insulated duct section'), 6)
        self.assertEqual(text.count('Evaporative cooling machine'), 1)
        self.assertEqual(text.count(SCOPE_TEXT), 4)
        self.assertIn('Total amount with GST', text)
        self.assertNotIn('Discount', text)
        self.assertIn('12.5', text)

    def test_multi_page_offer_and_mixed_gst(self):
        self.data['items'] = [dict(self.fan, description=f'Equipment {i}', specifications='Blower ' * 25,
                                   discount_percent='5', tax_percent='12' if i else '18') for i in range(20)]
        quote = self.quotation()
        response = self.api.get(f'{self.base}{quote.pk}/offer.pdf')
        pdf = PdfReader(BytesIO(b''.join(response.streaming_content)))
        self.assertGreater(len(pdf.pages), 6)
        text = ' '.join(' '.join(p.extract_text() for p in pdf.pages).split())
        for label in ['GST @ 12%', 'GST @ 18%', 'Equipment 19', 'Discount']:
            self.assertIn(label, text)

    def test_register(self):
        doc = self.create()
        for search in ['Foundry', 'AC-5', 'Buyer']:
            data = self.api.get(self.base, {'kind': 'enquiry', 'search': search, 'priority': 'High',
                                            'from': doc.document_date.isoformat()}).data
            self.assertEqual(len(data['register_columns']), 33)
            self.assertEqual(data['count'], 1)
            self.assertEqual(data['results'][0]['year'], doc.document_date.year)
            self.assertIn('15000 CMH', data['results'][0]['capacity'])
        self.assertEqual(self.api.get(self.base, {'kind': 'enquiry', 'priority': 'Low'}).data['count'], 0)
        self.data['enquiry_details']['competitor_price'] = '-1'
        self.assertEqual(self.api.post(self.base, self.data, format='json').status_code, 400)

    def test_barge_isolation(self):
        barge = licensed_manufacturer(name='Barge Cranes', slug='barge-cranes', industry='Cranes')
        Membership.objects.create(user=self.user, manufacturer=barge, role='admin')
        url = self.base.replace('aircare', 'barge-cranes')
        self.data.pop('enquiry_details')
        self.assertEqual(self.api.post(url, self.data, format='json').status_code, 400)
        self.fan.pop('aircare_details')
        self.data['items'] = [self.fan]
        result = self.api.post(url, self.data, format='json').data
        self.assertNotIn('aircare_details', result['items'][0])
        self.assertEqual(Decimal(result['total_amount']), 2678423)
        doc = Document.objects.get(pk=result['id'])
        doc.status = 'qualified'
        doc.save()
        quote = services.convert(doc, self.user)
        self.assertEqual(quote.total_amount, doc.total_amount)
        self.assertNotIn('register_columns', self.api.get(url, {'kind': 'enquiry'}).data)
        self.assertEqual(self.api.get(f'{url}{quote.pk}/offer.pdf').status_code, 404)
