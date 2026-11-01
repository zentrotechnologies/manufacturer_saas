import uuid
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from rest_framework.test import APIClient
from core.testing import licensed_manufacturer
from core.models import Membership
from Commercial.models import Document


class OverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user(username='overview-admin')
        cls.employee = get_user_model().objects.create_user(username='overview-employee')
        cls.outsider = get_user_model().objects.create_superuser(username='overview-platform', password='test-only-password')
        cls.tenant = licensed_manufacturer(name='Overview factory', slug='overview-factory', industry='Manufacturing')
        cls.other = licensed_manufacturer(name='Other factory', slug='overview-other', industry='Manufacturing')
        for user, role in [(cls.admin, 'admin'), (cls.employee, 'employee')]:
            Membership.objects.create(user=user, manufacturer=cls.tenant, role=role)
        for tenant, reference in [(cls.tenant, 'VISIBLE'), (cls.other, 'PRIVATE')]:
            Document.objects.create(manufacturer=tenant, created_by=cls.admin, kind='enquiry', reference=reference,
                                    customer_name='Buyer', subject='Equipment')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.url = '/api/Reports/overview-factory/overview/'

    def check_counts(self):
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        modules = {row['key']: row for row in response.data['modules']}
        self.assertEqual(len(modules), 6)
        self.assertEqual(modules['sales']['count'], 1)
        self.assertEqual(modules['sales']['breakdown'], [{'kind': 'enquiry', 'status': 'draft', 'count': 1}])
        self.assertTrue(all(row['count'] == 0 for key, row in modules.items() if key != 'sales'))
        self.assertNotIn('PRIVATE', str(response.data))

    def test_counts_are_scoped_and_employee_can_read_without_financial_data(self):
        self.check_counts()
        self.api.force_authenticate(self.employee)
        self.check_counts()
        self.assertEqual(self.api.get(self.url, {'status': 'draft'}).status_code, 400)
        self.assertEqual(self.api.post(self.url, {}).status_code, 405)

    def test_foreign_tenant_and_platform_without_membership_are_denied(self):
        self.assertEqual(self.api.get('/api/Reports/overview-other/overview/').status_code, 404)
        self.api.force_authenticate(self.outsider)
        self.assertEqual(self.api.get(self.url).status_code, 404)
        self.api.force_authenticate(None)
        self.assertIn(self.api.get(self.url).status_code, [401, 403])

    def test_inactive_membership_is_denied(self):
        Membership.objects.filter(user=self.admin, manufacturer=self.tenant).update(active=False)
        self.assertEqual(self.api.get(self.url).status_code, 404)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL RLS required')
    def test_counts_work_with_restricted_postgresql_role(self):
        role = 'overview_test_' + uuid.uuid4().hex[:12]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            self.check_counts()
            self.assertEqual(self.api.get('/api/Reports/overview-other/overview/').status_code, 404)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')


class PopulatedOverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from ManufacturingFulfilment.test_shipping import ShippingTests
        ShippingTests.setUpTestData.__func__(cls)

    def test_all_module_groups_match_saved_documents_without_join_multiplication(self):
        from ManufacturingEngineering.models import Package
        from ManufacturingSupply.models import Document as SupplyDocument
        from ManufacturingProduction.models import Job
        from ManufacturingFulfilment.models import Pack, Shipment
        api = APIClient()
        api.force_authenticate(self.admin)
        response = api.get('/api/Reports/packing-test/overview/')
        self.assertEqual(response.status_code, 200, response.data)
        modules = {row['key']: row for row in response.data['modules']}
        for key, model in [('sales', Document), ('engineering', Package), ('supply', SupplyDocument),
                           ('production', Job), ('packing', Pack), ('shipping', Shipment)]:
            rows = model.objects.filter(manufacturer=self.tenant)
            self.assertEqual(modules[key]['count'], rows.count())
            self.assertEqual(sum(row['count'] for row in modules[key]['breakdown']), rows.count())
            for group in modules[key]['breakdown']:
                self.assertEqual(rows.filter(**{field: value for field, value in group.items() if field != 'count'}).count(), group['count'])
