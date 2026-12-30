from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Membership
from core.permissions import role_rules
from ManufacturingMasters.models import Item, Party
from . import tests as commercial_fixtures


class SalespersonLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        commercial_fixtures.CommercialWorkflowTests.setUpTestData.__func__(cls)
        cls.customer = Party.objects.create(manufacturer=cls.tenant, code='BUYER', name='Customer', kind='customer')
        cls.both = Party.objects.create(manufacturer=cls.tenant, code='BOTH', name='Customer and vendor', kind='both')
        cls.vendor = Party.objects.create(manufacturer=cls.tenant, code='VENDOR', name='Supplier', kind='vendor')
        cls.inactive = Party.objects.create(manufacturer=cls.tenant, code='OLD', name='Old customer', kind='customer', active=False)
        cls.foreign = Party.objects.create(manufacturer=cls.other_tenant, code='FOREIGN', name='Other customer', kind='customer')
        cls.item = Item.objects.create(manufacturer=cls.tenant, code='CRANE', name='Crane', item_type='finished', supply_route='make', unit='NOS')
        cls.foreign_item = Item.objects.create(manufacturer=cls.other_tenant, code='FOREIGN', name='Other item', item_type='finished', supply_route='make', unit='NOS')
        cls.inactive_item = Item.objects.create(manufacturer=cls.tenant, code='OLD', name='Old item', item_type='finished', supply_route='make', unit='NOS', active=False)

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.workspace = '/api/workspace/commercial-test/'
        self.root = '/api/Commercial/commercial-test/'
        self.masters = '/api/Masters/commercial-test/'
        template = self.api.get(self.workspace+'roles/?template=1')
        self.assertEqual(template.status_code, 200, template.data)
        rules = template.data['rules']
        rules['commercial'] = {'read': True, 'manage': True, 'export': False}
        created = self.api.post(self.workspace+'roles/', {
            'name': 'Salesman', 'active': True, 'version': 0,
            'rules': rules, 'reason': 'Local test approved sales role'
        }, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.role = created.data
        membership = Membership.objects.get(user=self.employee, manufacturer=self.tenant)
        assigned = self.api.post(self.workspace+f'role-members/{membership.pk}/', {
            'role_id': self.role['id'], 'previous_role_id': None,
            'reason': 'Local test approved role assignment'
        }, format='json')
        self.assertEqual(assigned.status_code, 200, assigned.data)
        self.api.force_authenticate(self.employee)

    def update_role(self, **updates):
        self.api.force_authenticate(self.admin)
        payload = {key: self.role[key] for key in ('name','active','version','rules')}
        payload.update(updates, reason='Local test permission revision')
        result = self.api.post(self.workspace+f"roles/{self.role['id']}/",payload,format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.api.force_authenticate(self.employee)

    def lookup(self, kind, **query):
        return self.api.get(self.root + f'master-lookup/{kind}/', query)

    def defaults(self, kind, record):
        return self.api.get(self.root + f'master-defaults/{kind}/{record.pk}/')

    def test_salesman_can_search_copy_and_save_without_masters_permission(self):
        result = self.lookup('parties', search='Customer', category='vendor', active='all')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result['Cache-Control'], 'private, no-store')
        self.assertEqual({row['id'] for row in result.data['results']}, {self.customer.pk, self.both.pk})
        for row in result.data['results']:
            self.assertEqual(set(row), {'id', 'code', 'name'})
        items = self.lookup('items')
        self.assertEqual(items.status_code, 200, items.data)
        self.assertEqual([row['id'] for row in items.data['results']], [self.item.pk])
        customer = self.defaults('customer', self.customer)
        item = self.defaults('item', self.item)
        self.assertEqual(customer.status_code, 200, customer.data)
        self.assertEqual(item.status_code, 200, item.data)
        payload = commercial_fixtures.CommercialWorkflowTests.payload(self)
        payload.update(customer.data['defaults'])
        payload['items'][0].update(item.data['defaults'])
        result = self.api.post(self.root + 'documents/', payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.api.get(self.masters+'parties/').status_code, 403)
        self.assertEqual(self.api.post(self.masters+'items/', {}, format='json').status_code, 403)

    def test_no_foreign_inactive_or_vendor_only_defaults(self):
        for kind, record in [('customer', self.foreign), ('customer', self.inactive),
                             ('customer', self.vendor), ('item', self.foreign_item),
                             ('item', self.inactive_item)]:
            self.assertEqual(self.defaults(kind, record).status_code, 404)
        self.assertEqual(self.api.get('/api/Commercial/commercial-other/master-lookup/items/').status_code, 404)
        self.assertEqual(self.lookup('invalid').status_code, 400)
        self.assertEqual(self.lookup('items', search='x'*201).status_code, 400)
        self.assertEqual(self.api.post(self.root+'master-lookup/items/', {}, format='json').status_code, 405)

    def assert_draft_access_denied(self):
        self.assertEqual(self.lookup('items').status_code, 403)
        self.assertEqual(self.defaults('customer', self.customer).status_code, 403)
        self.assertEqual(self.api.post(self.root+'documents/', {}, format='json').status_code, 403)

    def test_read_only_role_cannot_use_draft_lookups_or_write(self):
        rules = self.role['rules']
        rules['commercial']['manage'] = False
        self.update_role(rules=rules)
        self.assert_draft_access_denied()

    def test_inactive_role_cannot_use_draft_lookups_or_write(self):
        self.update_role(active=False)
        self.assert_draft_access_denied()

    def test_company_entitlement_still_limits_draft_access(self):
        rules = role_rules('admin')
        rules['commercial']['manage'] = False
        platform = get_user_model().objects.create_user(username='sales-test-platform', is_superuser=True)
        self.api.force_authenticate(platform)
        result = self.api.post(self.workspace+'entitlements/', {
            'version': 0, 'rules': rules, 'reason': 'Local test company ceiling'
        }, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.api.force_authenticate(self.employee)
        self.assert_draft_access_denied()
