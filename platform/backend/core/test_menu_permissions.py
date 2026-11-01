from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.db import connection
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from .models import Membership
from .navigation import menu
from .permissions import capabilities, require_capability, role_rules
from .testing import licensed_manufacturer


class MenuMatrixTests(SimpleTestCase):
    def setUp(self):
        mocked = patch('core.permissions.effective_rules', side_effect=lambda member: role_rules(member.role))
        mocked.start()
        self.addCleanup(mocked.stop)
    def test_admin_and_employee_share_every_permitted_group_in_fixed_order(self):
        admin = menu('admin', 'fixture')
        employee = menu('employee', 'fixture')
        self.assertEqual([g['label'] for g in admin], ['Workspace', 'Enquiry & Quotation (CRM)', 'Sales (ERP)', 'Manufacturing',
            'Supply & delivery', 'People & workplace', 'Finance', 'Company & account'])
        for group in employee:
            canonical = next(g for g in admin if g['label'] == group['label'])
            self.assertEqual([i['id'] for i in group['items']],
                [i['id'] for i in canonical['items'] if capabilities('employee', i['module'])['read']])
        self.assertNotIn('Finance', [g['label'] for g in employee])

    def test_commercial_sections_resolve_and_keep_existing_permissions(self):
        from urllib.parse import urlsplit, parse_qs
        from django.urls import resolve
        from django.template.loader import get_template
        get_template('Commercial/workspace.html')
        groups = menu('admin', 'fixture')
        links = [item for group in groups for item in group['items']]
        for item in links:
            resolve(urlsplit(item['href']).path)
        commercial = [item for item in links if item['module'] == 'commercial']
        self.assertEqual([parse_qs(urlsplit(i['href']).query)['section'][0]
            for i in commercial], ['enquiry', 'quotation', 'sales_order'])
        self.assertTrue(all(i['permissions'] == capabilities('admin', 'commercial')
            for i in commercial))
        rules = {i['module']: i['permissions'] for i in links}
        rules['commercial'] = {'read': False, 'manage': False, 'export': False}
        restricted = menu('admin', 'fixture', rules)
        self.assertFalse(any(i['module'] == 'commercial' for g in restricted for i in g['items']))
        self.assertNotIn('Enquiry & Quotation (CRM)', [g['label'] for g in restricted])
        self.assertIn('Sales (ERP)', [g['label'] for g in restricted])  # Order tracker keeps its own gate.

    def test_platform_never_inherits_manufacturer_business_menu(self):
        items = [i for group in menu('platform', 'fixture') for i in group['items']]
        self.assertEqual({i['module'] for i in items},
            {'overview', 'manufacturers', 'accounts', 'workflows', 'settings', 'access', 'security', 'permissions'})
        self.assertTrue(all('manufacturer=fixture' in i['href'] for i in items))

    def test_unknown_role_and_module_fail_closed(self):
        self.assertEqual(menu('unexpected', 'fixture'), [])
        for role in ('employee', 'admin', 'platform', 'unexpected'):
            with self.assertRaises(PermissionDenied):
                require_capability(SimpleNamespace(role=role), 'unknown')

    def test_employee_business_writes_and_accounting_denied(self):
        member = SimpleNamespace(role='employee')
        for module in ('masters', 'commercial', 'engineering', 'supply', 'production', 'fulfilment'):
            require_capability(member, module)
            with self.assertRaises(PermissionDenied):
                require_capability(member, module, writing=True)
        for module in ('accounting', 'journals', 'reviews', 'posting', 'ledger', 'settings', 'access'):
            with self.assertRaises(PermissionDenied):
                require_capability(member, module)
        self.assertTrue(capabilities('employee', 'requests')['approve_assigned_requests'])
        self.assertFalse(capabilities('employee', 'requests')['manage'])


class MenuAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant = licensed_manufacturer(name='Menu fixture', slug='menu-fixture', industry='Assembly')
        cls.foreign = licensed_manufacturer(name='Foreign fixture', slug='foreign-fixture', industry='Assembly')
        users = get_user_model()
        cls.admin = users.objects.create_user(username='menu-admin')
        cls.employee = users.objects.create_user(username='menu-employee')
        cls.platform = users.objects.create_user(username='menu-platform', is_superuser=True, is_staff=True)
        Membership.objects.create(user=cls.admin, manufacturer=cls.tenant, role='admin')
        Membership.objects.create(user=cls.employee, manufacturer=cls.tenant, role='employee')

    def setUp(self):
        self.client = APIClient()

    def test_exact_role_menus_and_api_permissions_agree(self):
        for user, role in ((self.admin, 'admin'), (self.employee, 'employee'), (self.platform, 'platform')):
            self.client.force_authenticate(user)
            response = self.client.get('/api/workspace/navigation/?manufacturer=menu-fixture')
            self.assertEqual(response.status_code, 200)
            data = response.json()['data']
            self.assertEqual(data['role'], role)
            self.assertEqual(data['groups'], menu(role, 'menu-fixture'))
            self.assertEqual(self.client.get('/api/Accounting/menu-fixture/books/').status_code,
                200 if role == 'admin' else 403 if role == 'employee' else 404)
            self.assertEqual(self.client.get('/api/Masters/menu-fixture/items/').status_code,
                404 if role == 'platform' else 200)
            if role == 'employee':
                self.assertEqual(self.client.post('/api/Masters/menu-fixture/items/', {}, format='json').status_code, 403)

    def test_foreign_inactive_and_invalid_filters_do_not_fall_back(self):
        self.client.force_authenticate(self.employee)
        for query in ('manufacturer=foreign-fixture', 'manufacturer=missing'):
            self.assertEqual(self.client.get('/api/workspace/navigation/?' + query).status_code, 404)
        for query in ('role=admin', 'manufacturer=menu-fixture&manufacturer=foreign-fixture'):
            self.assertEqual(self.client.get('/api/workspace/navigation/?' + query).status_code, 400)
        Membership.objects.filter(user=self.employee).update(active=False)
        self.assertEqual(self.client.get('/api/workspace/navigation/?manufacturer=menu-fixture').status_code, 404)
        self.assertEqual(self.client.get('/api/workspace/navigation/').json()['data']['groups'], [])

    def test_jwt_authentication_and_private_menu_response(self):
        from .jwt import issue_token
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + issue_token(self.employee))
        response = self.client.get('/api/workspace/navigation/?manufacturer=menu-fixture')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['role'], 'employee')
        self.assertIn('no-store', response['Cache-Control'])
        self.client.credentials()
        self.assertEqual(self.client.get('/api/workspace/navigation/').status_code, 401)

    def test_role_is_selected_per_membership_not_per_user(self):
        Membership.objects.create(user=self.admin, manufacturer=self.foreign, role='employee')
        self.client.force_authenticate(self.admin)
        first = self.client.get('/api/workspace/navigation/?manufacturer=menu-fixture').json()['data']
        second = self.client.get('/api/workspace/navigation/?manufacturer=foreign-fixture').json()['data']
        self.assertEqual(first['role'], 'admin')
        self.assertEqual(second['role'], 'employee')
        self.assertIn('Finance', [g['label'] for g in first['groups']])
        self.assertNotIn('Finance', [g['label'] for g in second['groups']])

    @skipUnless(connection.vendor == 'postgresql', 'Restricted-role acceptance requires PostgreSQL')
    def test_actual_jwt_under_restricted_role_preserves_menu_isolation(self):
        from .jwt import issue_token
        token = issue_token(self.employee)
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_accountsession,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                self.assertEqual(cursor.fetchone(), (False, False))
            self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
            response = self.client.get('/api/workspace/navigation/?manufacturer=menu-fixture')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['data']['groups'], menu('employee', 'menu-fixture'))
            self.assertEqual(self.client.get('/api/workspace/navigation/?manufacturer=foreign-fixture').status_code, 404)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')
