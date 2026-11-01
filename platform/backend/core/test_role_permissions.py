from copy import deepcopy
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection, transaction, DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Membership
from .permission_models import RolePermissionPolicy, RolePermissionEvent
from .permissions import role_rules
from .testing import licensed_manufacturer
from .tenancy import tenant_scope


class RolePermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = licensed_manufacturer(name='Permission fixture', slug='permission-fixture', industry='Assembly')
        cls.foreign = licensed_manufacturer(name='Foreign fixture', slug='permission-foreign', industry='Assembly')
        users = get_user_model()
        cls.admin = users.objects.create_user(username='permission-admin')
        cls.employee = users.objects.create_user(username='permission-worker')
        cls.platform = users.objects.create_user(username='permission-platform', is_superuser=True)
        Membership.objects.create(user=cls.admin, manufacturer=cls.company, role='admin')
        Membership.objects.create(user=cls.employee, manufacturer=cls.company, role='employee')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.root = '/api/workspace/permission-fixture/role-permissions/'

    def save(self, role='employee', rules=None, version=0):
        return self.api.post(self.root + role + '/', {'rules': rules or role_rules(role),
            'version': version, 'reason': 'Verified synthetic role permission decision'}, format='json')

    def test_defaults_do_not_create_policy_rows(self):
        result = self.api.get(self.root + 'employee/').json()['data']
        self.assertEqual(result['rules'], role_rules('employee'))
        self.assertEqual(result['version'], 0)
        self.assertFalse(RolePermissionPolicy.objects.exists())

    def test_employee_menu_and_api_restriction_are_both_enforced(self):
        rules = role_rules('employee')
        rules['masters']['read'] = False
        result = self.save(rules=rules)
        self.assertEqual(result.status_code, 200, result.data)
        self.api.force_authenticate(self.employee)
        menu = self.api.get('/api/workspace/navigation/?manufacturer=permission-fixture').json()['data']
        self.assertNotIn('masters', [i['module'] for g in menu['groups'] for i in g['items']])
        self.assertEqual(self.api.get('/api/Masters/permission-fixture/items/').status_code, 403)
        context = self.api.get('/api/workspace/context/').json()['data']
        self.assertFalse(context['memberships'][0]['permissions']['masters']['read'])

    def test_admin_manage_can_be_removed_without_removing_view_or_permission_editor(self):
        rules = role_rules('admin')
        rules['masters']['manage'] = False
        self.assertEqual(self.save('admin', rules).status_code, 200)
        self.assertEqual(self.api.get('/api/Masters/permission-fixture/items/').status_code, 200)
        self.assertEqual(self.api.post('/api/Masters/permission-fixture/items/', {}, format='json').status_code, 403)
        self.assertEqual(self.api.get(self.root + 'admin/').status_code, 200)

    def test_legacy_account_creation_does_not_bypass_people_policy(self):
        rules = role_rules('admin'); rules['people']['manage'] = False
        self.assertEqual(self.save('admin', rules).status_code, 200)
        self.assertEqual(self.api.post('/api/workspace/permission-fixture/accounts/', {}, format='json').status_code, 403)

    def test_manage_and_export_restrictions_cover_every_supported_business_family(self):
        rules = role_rules('admin')
        for module, actions in rules.items():
            if module not in ('overview', 'security', 'permissions', 'accounts'):
                actions['manage'] = False
                actions['export'] = False
        self.assertEqual(self.save('admin', rules).status_code, 200)
        paths = ['Commercial/permission-fixture/documents/', 'Masters/permission-fixture/items/',
            'Engineering/permission-fixture/packages/', 'Supply/permission-fixture/documents/',
            'Production/permission-fixture/jobs/', 'Fulfilment/permission-fixture/packs/',
            'Fulfilment/permission-fixture/shipments/', 'People/permission-fixture/employees/',
            'Attendance/permission-fixture/workplaces/', 'Requests/permission-fixture/types/',
            'Notifications/permission-fixture/deliveries/1/retry/', 'Reports/permission-fixture/stock/export/',
            'Accounting/permission-fixture/books/', 'Accounting/permission-fixture/journals/',
            'Accounting/permission-fixture/journals/1/review/', 'Accounting/permission-fixture/review-policies/1/',
            'Accounting/permission-fixture/ledger/posting-reviews/1/post/',
            'Accounting/permission-fixture/ledger/entries/1/reverse/']
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.api.post('/api/'+path, {}, format='json').status_code, 403)
        self.assertEqual(self.api.get('/api/Masters/permission-fixture/items/').status_code, 200)

    def test_hidden_modules_cannot_be_opened_through_direct_get_requests(self):
        rules = role_rules('admin')
        for module, actions in rules.items():
            if module not in ('overview', 'security', 'permissions', 'accounts'):
                actions.update(read=False, manage=False, export=False)
        self.assertEqual(self.save('admin', rules).status_code, 200)
        for path in ['Commercial/permission-fixture/documents/', 'Masters/permission-fixture/items/',
                     'People/permission-fixture/employees/', 'Accounting/permission-fixture/books/',
                     'Reports/permission-fixture/overview/', 'workspace/permission-fixture/profile/']:
            with self.subTest(path=path):
                self.assertEqual(self.api.get('/api/'+path).status_code, 403)
        self.assertEqual(self.api.get(self.root+'admin/').status_code, 200)
        summary = self.api.get('/api/workspace/summary/?tenant=permission-fixture').json()['data']
        self.assertEqual(summary, {'orders': None, 'employees': None, 'workflows': None})

    def test_ceiling_protection_dependency_and_unknown_fields(self):
        for mutate in (lambda r:r['accounting'].update(read=True), lambda r:r['masters'].update(manage=True),
                       lambda r:r['security'].update(read=False), lambda r:r.update(fake={'read':True})):
            rules = role_rules('employee'); mutate(rules)
            self.assertEqual(self.save(rules=rules).status_code, 400)
        rules = role_rules('admin'); rules['accounting'] = {'read':False,'manage':False,'export':False}
        self.assertEqual(self.save('admin', rules).status_code, 400)
        self.assertEqual(self.api.post(self.root+'admin/', {'rules':role_rules('admin'),'version':0,
            'reason':'Synthetic policy reason', 'extra':True}, format='json').status_code, 400)
        self.assertEqual(RolePermissionPolicy.objects.count(), 0)

    def test_stale_revision_retains_exact_audit_and_can_restore_defaults(self):
        rules = role_rules('employee');rules['masters']['read'] = False
        self.assertEqual(self.save(rules=rules).status_code, 200)
        self.assertEqual(self.save(version=0).status_code, 409)
        self.assertEqual(self.save(version=1).status_code, 200)
        events = self.api.get(self.root+'employee/history/?page_size=10').json()['data']
        self.assertEqual(events['count'], 2)
        self.assertEqual(events['results'][1]['snapshot']['rules'], rules)
        self.assertEqual(events['results'][0]['version'], 2)
        self.assertEqual(events['results'][0]['actor'], self.admin.username)

    def test_employee_foreign_platform_and_platform_role_boundaries(self):
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.root+'employee/').status_code, 403)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.get('/api/workspace/permission-foreign/role-permissions/admin/').status_code, 404)
        self.assertEqual(self.api.get(self.root+'platform/').status_code, 400)
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get('/api/workspace/permission-foreign/role-permissions/admin/').status_code, 200)
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.api.get('/api/Masters/permission-fixture/items/').status_code, 404)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL audit enforcement')
    def test_database_rejects_privilege_expansion_and_missing_history(self):
        with tenant_scope(self.admin.pk, self.company.pk):
            rules = role_rules('employee'); rules['masters']['manage'] = True
            with self.assertRaises(DatabaseError), transaction.atomic():
                RolePermissionPolicy.objects.create(manufacturer=self.company, role='employee', rules=rules)
            with self.assertRaises(DatabaseError), transaction.atomic():
                RolePermissionPolicy.objects.create(manufacturer=self.company, role='employee', rules=role_rules('employee'))
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS role_audit_required IMMEDIATE')
            self.assertEqual(RolePermissionPolicy.objects.count(), 0)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL permission storage acceptance')
    def test_runtime_role_and_append_only_history(self):
        from .jwt import issue_token
        token = issue_token(self.admin)
        self.api.force_authenticate(None)
        self.api.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_accountsession,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            response = self.save()
            self.assertEqual(response.status_code, 200, response.data)
            with tenant_scope(self.admin.pk, self.company.pk):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    RolePermissionEvent.objects.all().update(reason='Invalid rewrite of retained permission history')
            with tenant_scope(self.employee.pk, self.company.pk):
                self.assertEqual(RolePermissionPolicy.objects.count(), 1)
                self.assertEqual(RolePermissionEvent.objects.count(), 0)
            with tenant_scope(self.admin.pk, self.foreign.pk):
                self.assertEqual(RolePermissionPolicy.objects.count(), 0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
