# git push origin main
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from pypdf import PdfReader
from rest_framework.test import APIClient

from core.models import Membership
from core.testing import licensed_manufacturer
from . import services
from .offer_pdf import render_offer
from .serializers import DocumentInput


def fixture():
    company = dict(name='Aircare', legal_name='Aircare Legal Ltd', address='Pune',
                   gstin='', contact_phone='', contact_email='')
    document = dict(reference='QUO/2026/001', revision_number=2, document_date='2026-12-17',
                    customer_name='Buyer & Sons', contact_person='Buyer', subject='Cooling system',
                    billing_address='Bill address', shipping_address='Ship address', currency='INR',
                    status='draft', subtotal='275.00', discount_amount='27.50', tax_amount='44.55',
                    freight_amount='10.00', total_amount='302.05', payment_terms='Actual payment terms',
                    delivery_terms='Actual delivery terms', warranty_terms='Actual warranty',
                    valid_until='2026-12-24', quotation_details={'signatory_name': 'Approved salesperson',
                    'bank_details': 'Account: APPROVED-ACCOUNT', 'performance_notes': 'Project-specific performance'},
                    items=[dict(description='Cooling <unit>', specifications='18000 CMH / axial flow',
                                hsn_code='8415', quantity='2', unit='NOS', unit_price='100.00',
                                supply='50.00', installation='25.00', total_amount='292.05')])
    return document, company


class OfferPDFRenderingTests(SimpleTestCase):
    def test_six_page_offer_uses_saved_values_and_editable_terms(self):
        document, company = fixture()
        pdf = PdfReader(render_offer(document, company))
        self.assertEqual(len(pdf.pages), 6)
        text = '\n'.join(page.extract_text() for page in pdf.pages)
        for expected in ['Buyer & Sons', 'Cooling <unit>', '302.05', '292.05', 'SCOPE OF WORK',
                         'EXCLUSION', 'PAYMENT TERM AND DELIVERY SCHEDULE', 'BANK DETAILS',
                         'Actual payment terms', 'APPROVED-ACCOUNT', 'Approved salesperson',
                         'Project-specific performance', 'DRAFT / NOT A CONFIRMED OFFER']:
            self.assertIn(expected, text)
        self.assertNotIn('Suhana', text)
        self.assertNotIn('7161274092', text)

    def test_large_scope_paginates_and_accepted_offer_has_no_draft_mark(self):
        document, company = fixture()
        document['status'] = 'accepted'
        document['items'] = [{**document['items'][0], 'description': f'Item {i}',
                              'specifications': 'Detailed specifications. ' * 25} for i in range(35)]
        pdf = PdfReader(render_offer(document, company))
        text = '\n'.join(page.extract_text() for page in pdf.pages)
        self.assertGreater(len(pdf.pages), 6)
        self.assertIn('Item 34', text)
        self.assertIn('BANK DETAILS', text)
        self.assertNotIn('DRAFT / NOT A CONFIRMED OFFER', text)


class OfferPDFAPITests(TestCase):
    def setUp(self):
        self.company = licensed_manufacturer(name='Aircare', slug='aircare', industry='Cooling')
        self.user = get_user_model().objects.create_user(username='offer-admin')
        Membership.objects.create(manufacturer=self.company, user=self.user, role='admin')
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        values = dict(customer_name='Buyer', customer_email='buyer@example.com', subject='Cooling',
                      quotation_details={'bank_details': 'Account: PRIVATE'},
                      items=[dict(description='Fan', unit='NOS', quantity='2', unit_price='100',
                                  supply='50', installation='25')])
        serializer = DocumentInput(data=values, context={'tenant': self.company})
        serializer.is_valid(raise_exception=True)
        self.quote = services.create(self.company, self.user, 'quotation', dict(serializer.validated_data))
        self.url = f'/api/Commercial/aircare/documents/{self.quote.pk}/offer.pdf'

    def test_inline_and_download_are_private_pdf_responses(self):
        for suffix, disposition in [('', 'inline'), ('?download=1', 'attachment')]:
            response = self.api.get(self.url + suffix)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'application/pdf')
            self.assertIn(disposition, response['Content-Disposition'])
            self.assertEqual(response['Cache-Control'], 'private, no-store')
            pdf = PdfReader(BytesIO(b''.join(response.streaming_content)))
            self.assertIn('PRIVATE', pdf.pages[-1].extract_text())

    def test_other_tenant_cannot_download_and_non_quotation_is_rejected(self):
        other = licensed_manufacturer(name='Other', slug='other-offer', industry='Engineering')
        user = get_user_model().objects.create_user(username='other-offer-admin')
        Membership.objects.create(manufacturer=other, user=user, role='admin')
        self.api.force_authenticate(user)
        self.assertEqual(self.api.get(self.url).status_code, 404)
        self.assertEqual(self.api.get(self.url.replace('/aircare/', '/other-offer/')).status_code, 404)
        self.api.force_authenticate(self.user)
        self.quote.kind = 'enquiry'
        self.quote.save()
        self.assertEqual(self.api.get(self.url).status_code, 404)

    def test_offer_details_are_validated_and_retained_on_revision(self):
        self.quote.status = 'issued'
        self.quote.save()
        revised = services.convert(self.quote, self.user, revision=True)
        self.assertEqual(revised.quotation_details, {'bank_details': 'Account: PRIVATE'})
        serializer = DocumentInput(self.quote, data={'quotation_details': {'unexpected': 'x'}}, partial=True,
                                   context={'tenant': self.company})
        self.assertFalse(serializer.is_valid())
