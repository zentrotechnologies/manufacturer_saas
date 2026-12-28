from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from core.testing import licensed_manufacturer
from core.models import Membership
from .aircare import ENQUIRY_CHOICES
from .serializers import DocumentInput, LineInput
from . import services
from .models import Document


class AircareValidationTests(SimpleTestCase):
    def test_choices_are_validated_and_tenant_scoped(self):
        details = {key: values[0] for key, values in ENQUIRY_CHOICES.items()}
        self.assertEqual(len(details), 10)
        serializer = DocumentInput(context={'tenant': SimpleNamespace(slug='aircare')})
        self.assertEqual(serializer.validate_enquiry_details(details), details)
        from rest_framework.exceptions import ValidationError
        for invalid in [{'priority': 'urgent'}, {'unknown': 'x'}, [], {'probability': 20}]:
            with self.assertRaises(ValidationError):
                serializer.validate_enquiry_details(invalid)
        with self.assertRaises(ValidationError):
            DocumentInput(context={'tenant': SimpleNamespace(slug='barge-cranes')}).validate_enquiry_details(details)

    def test_optional_numbers_reject_negative_and_excess_precision(self):
        values = {'description': 'Fan', 'unit': 'NOS', 'quantity': '1'}
        for number in ['-1', '1.234', '10000000000']:
            serializer = LineInput(data={**values, 'supply': number})
            self.assertFalse(serializer.is_valid())
        serializer = LineInput(data={**values, 'supply': None, 'installation': '0'})
        self.assertTrue(serializer.is_valid(), serializer.errors)


class AircarePersistenceTests(TestCase):
    def setUp(self):
        self.tenant = licensed_manufacturer(name='Aircare', slug='aircare', industry='HVAC')
        self.user = get_user_model().objects.create_user(username='aircare-admin')
        Membership.objects.create(manufacturer=self.tenant, user=self.user, role='admin')
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        self.base = '/api/Commercial/aircare/documents/'

    def test_enquiry_without_addresses_terms_dates_and_round_trip_conversion(self):
        details = {key: values[-1] for key, values in ENQUIRY_CHOICES.items()}
        response = self.api.post(self.base, {
            'kind': 'enquiry', 'customer_name': 'Buyer', 'customer_email': 'buyer@example.com',
            'subject': 'Cooling project', 'enquiry_details': details,
            'items': [{'description': 'Cooling unit', 'unit': 'NOS', 'quantity': '2',
                       'unit_price': '100', 'supply': '500', 'installation': '99.50'}],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        document = Document.objects.get(pk=response.data['id'])
        services.validate_submit(document)
        self.assertEqual(document.enquiry_details, details)
        self.assertEqual(document.total_amount, Decimal('200.00'))
        copied = services.copy_values(document)
        quote = services.create(self.tenant, self.user, 'quotation', copied, source=document)
        self.assertEqual(quote.enquiry_details, details)
        self.assertEqual(quote.items.get().supply, Decimal('500'))
        self.assertEqual(quote.items.get().installation, Decimal('99.50'))
        self.assertEqual(quote.total_amount, Decimal('799.50'))
        self.assertEqual(self.api.get(self.base).data['enquiry_choices'], ENQUIRY_CHOICES)
        retrieved = self.api.get(self.base + str(quote.pk) + '/').data
        self.assertEqual(retrieved['items'][0]['installation'], Decimal('99.50'))
        from .emailing import render
        from .serializers import DocumentInput
        snapshot = {
            'document': DocumentInput(quote).data, 'reference': quote.reference, 'revision': 1,
            'subtotal': '200.00', 'discount': '0', 'tax': '0', 'total': '200.00',
            'company': dict(slug='aircare', name='Aircare', legal_name='', address='',
                            gstin='', email='', phone=''),
        }
        html = render(SimpleNamespace(snapshot=snapshot))[1]
        for label in ['Bill to', 'Ship to', '<th>Supply</th>', '<th>Installation</th>', '99.50']:
            self.assertIn(label, html)

    def test_aircare_enquiry_can_qualify_without_items_but_quotation_requires_items(self):
        payload = dict(kind='enquiry', customer_name='Buyer', customer_email='buyer@example.com',
                       subject='Cooling requirement', items=[])
        response = self.api.post(self.base, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        document = Document.objects.get(pk=response.data['id'])
        services.validate_submit(document)
        document.status = 'qualified'
        document.save()
        quote = services.convert(document, self.user)
        self.assertEqual(quote.kind, 'quotation')
        self.assertFalse(quote.items.exists())
        serializer = DocumentInput(quote, data={**payload, 'items': []}, context={'tenant': self.tenant})
        self.assertFalse(serializer.is_valid())
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            services.validate_submit(quote)

    def test_quotation_extra_charges_update_saved_totals_and_sales_order(self):
        values = {
            'customer_name': 'Buyer', 'customer_email': 'buyer@example.com', 'subject': 'Cooling',
            'items': [{'description': 'Cooling unit', 'unit': 'NOS', 'quantity': '2',
                       'unit_price': '100', 'supply': '50', 'installation': '25',
                       'discount_percent': '10', 'tax_percent': '18'}],
            'freight_amount': '10',
        }
        serializer = DocumentInput(data=values, context={'tenant': self.tenant})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        quote = services.create(self.tenant, self.user, 'quotation', dict(serializer.validated_data))
        # (2*100 + 50 + 25) - 10% + 18% tax + 10 freight.
        self.assertEqual(quote.subtotal, Decimal('275.00'))
        self.assertEqual(quote.discount_amount, Decimal('27.50'))
        self.assertEqual(quote.tax_amount, Decimal('44.55'))
        self.assertEqual(quote.total_amount, Decimal('302.05'))
        payload = DocumentInput(quote).data
        payload['items'][0]['supply'] = '150.00'
        response = self.api.patch(self.base + str(quote.pk) + '/',
                                  {**payload, 'version': quote.version}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        quote.refresh_from_db()
        self.assertEqual(quote.total_amount, Decimal('408.25'))
        reloaded = self.api.get(self.base + str(quote.pk) + '/').data
        self.assertEqual(reloaded['total_amount'], '408.25')
        self.assertEqual(reloaded['items'][0]['base_amount'], Decimal('375.00'))
        quote.status = 'accepted'
        quote.save()
        order = services.convert(quote, self.user)
        self.assertEqual(order.total_amount, quote.total_amount)
        self.assertEqual(order.items.get().supply, Decimal('150.00'))

    def test_blank_extra_charges_are_zero_and_other_tenants_keep_existing_pricing(self):
        values = {'customer_name': 'Buyer', 'subject': 'Fan', 'items': [
            {'description': 'Fan', 'unit': 'NOS', 'quantity': '2', 'unit_price': '100',
             'supply': None, 'installation': None}]}
        serializer = DocumentInput(data=values, context={'tenant': self.tenant})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        quote = services.create(self.tenant, self.user, 'quotation', dict(serializer.validated_data))
        self.assertEqual(quote.total_amount, Decimal('200.00'))
        other = licensed_manufacturer(name='Barge Cranes', slug='barge-cranes', industry='Engineering')
        values['items'][0].update(supply='500', installation='200')
        serializer = DocumentInput(data=values, context={'tenant': other})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        other_quote = services.create(other, self.user, 'quotation', dict(serializer.validated_data))
        self.assertEqual(other_quote.total_amount, Decimal('200.00'))

    def test_accepted_legacy_quote_is_not_silently_repriced_during_order_conversion(self):
        values = {'customer_name': 'Buyer', 'subject': 'Fan', 'items': [
            {'description': 'Fan', 'unit': 'NOS', 'quantity': '2', 'unit_price': '100',
             'supply': '50', 'installation': '25'}]}
        serializer = DocumentInput(data=values, context={'tenant': self.tenant})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        quote = services.create(self.tenant, self.user, 'quotation', dict(serializer.validated_data))
        # Represent the historical total from when these columns were informational.
        quote.subtotal = Decimal('200.00')
        quote.total_amount = Decimal('200.00')
        quote.status = 'accepted'
        quote.save()
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            services.convert(quote, self.user)
        self.assertFalse(quote.conversions.exists())
        quote.refresh_from_db()
        self.assertEqual(quote.total_amount, Decimal('200.00'))
