import uuid
from unittest import skipUnless
from django.db import connection
from django.test import TestCase
from rest_framework.test import APIClient
from ManufacturingMasters.models import Party, Item
from .models import Document
from . import tests as commercial_fixtures


class MasterDefaultsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        commercial_fixtures.CommercialWorkflowTests.setUpTestData.__func__(cls)
        cls.customer = Party.objects.create(manufacturer=cls.tenant, code='BUYER', name='Buyer trading name',
            legal_name='Buyer Legal Ltd', kind='both', email='buyer@example.test', phone='+919876543210',
            billing_address='Registered address', shipping_address='Delivery site', payment_terms='Net 30')
        cls.vendor = Party.objects.create(manufacturer=cls.tenant, code='VENDOR', name='Vendor only', kind='vendor')
        cls.item = Item.objects.create(manufacturer=cls.tenant, code='CRANE', name='Crane assembly',
            item_type='finished', supply_route='make', unit='SET', specifications='Drawing reviewed separately',
            hsn_code='8426', tax_percent='18.00')
        cls.foreign = Item.objects.create(manufacturer=cls.other_tenant, code='PRIVATE', name='Private item',
            item_type='finished', supply_route='make', unit='NOS')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.root = '/api/Commercial/commercial-test/'

    def defaults(self, kind, record):
        response = self.api.get(self.root + f'master-defaults/{kind}/{record.pk}/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        return response.data['defaults']

    def test_copy_is_read_only_and_saved_document_does_not_follow_master_edits(self):
        customer = self.defaults('customer', self.customer)
        item = self.defaults('item', self.item)
        self.assertEqual(customer['customer_name'], 'Buyer Legal Ltd')
        self.assertEqual(customer['contact_person'], '')
        self.assertEqual(item['unit'], 'SET')
        self.assertEqual(item['tax_percent'], '18.00')
        self.assertNotIn('quantity', item)
        self.assertNotIn('unit_price', item)
        self.assertEqual(Document.objects.count(), 0)
        payload = commercial_fixtures.CommercialWorkflowTests.payload(self)
        payload.update(customer)
        payload['items'][0].update(item)
        quantity, price = payload['items'][0]['quantity'], payload['items'][0]['unit_price']
        response = self.api.post(self.root + 'documents/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        pk = response.data['id']
        Party.objects.filter(pk=self.customer.pk).update(legal_name='Changed name', payment_terms='Changed terms')
        Item.objects.filter(pk=self.item.pk).update(name='Changed item', specifications='Changed specification')
        saved = self.api.get(self.root + f'documents/{pk}/').data
        self.assertEqual(saved['customer_name'], 'Buyer Legal Ltd')
        self.assertEqual(saved['payment_terms'], 'Net 30')
        self.assertEqual(saved['items'][0]['description'], 'Crane assembly')
        self.assertEqual(saved['items'][0]['specifications'], 'Drawing reviewed separately')
        self.assertEqual(str(saved['items'][0]['quantity']), str(quantity))
        self.assertEqual(str(saved['items'][0]['unit_price']), str(price))

    def test_inactive_foreign_vendor_and_unknown_choices_are_rejected(self):
        for kind, record in [('customer', self.vendor), ('item', self.foreign)]:
            self.assertEqual(self.api.get(self.root + f'master-defaults/{kind}/{record.pk}/').status_code, 404)
        Item.objects.filter(pk=self.item.pk).update(active=False)
        self.assertEqual(self.api.get(self.root + f'master-defaults/item/{self.item.pk}/').status_code, 404)
        self.assertEqual(self.api.get(self.root + f'master-defaults/unknown/{self.item.pk}/').status_code, 400)
        self.assertEqual(self.api.get(self.root + f'master-defaults/customer/{self.customer.pk}/', {'extra': 'x'}).status_code, 400)
        self.assertEqual(self.api.post(self.root + f'master-defaults/customer/{self.customer.pk}/', {}).status_code, 405)

    def test_employee_cannot_prepare_defaults(self):
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.root + f'master-defaults/customer/{self.customer.pk}/').status_code, 403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(self.root + f'master-defaults/customer/{self.customer.pk}/').status_code, 404)

    def test_oversized_legacy_master_data_is_rejected_without_truncation(self):
        Item.objects.filter(pk=self.item.pk).update(specifications='x' * 4001)
        result = self.api.get(self.root + f'master-defaults/item/{self.item.pk}/')
        self.assertEqual(result.status_code, 400)
        self.assertIn('specifications', result.data)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL RLS required')
    def test_restricted_role_can_read_only_own_eligible_master_defaults(self):
        role = 'commercial_defaults_' + uuid.uuid4().hex[:12]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            self.assertEqual(self.defaults('item', self.item)['description'], 'Crane assembly')
            self.assertEqual(self.api.get(self.root + f'master-defaults/item/{self.foreign.pk}/').status_code, 404)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')
