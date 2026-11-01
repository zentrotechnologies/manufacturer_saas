from core.testing import license_fixture
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Manufacturer, Membership, Workflow, WorkOrder, OrderEvent


class AccessAndWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_manufacturers', verbosity=0)
        cls.barge = Manufacturer.objects.get(slug='barge-cranes')
        cls.aircare = Manufacturer.objects.get(slug='aircare')
        license_fixture(cls.barge)
        license_fixture(cls.aircare)
        cls.user = get_user_model().objects.create_user(username='barge-admin', password='testing-only')
        cls.platform = get_user_model().objects.create_superuser(username='platform', password='testing-only')
        Membership.objects.create(user=cls.user, manufacturer=cls.barge, role='admin')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def create_order(self, reference='BC-001'):
        workflow = Workflow.objects.get(manufacturer=self.barge)
        return self.api.post('/api/barge-cranes/orders/', {'reference': reference,
            'customer': 'Pilot customer', 'product': 'EOT crane', 'workflow': workflow.pk}, format='json')

    def test_anonymous_denied(self):
        self.api.force_authenticate(None)
        self.assertIn(self.api.get('/api/barge-cranes/orders/').status_code, (401, 403))

    def test_cross_tenant_access_denied(self):
        self.assertEqual(self.api.get('/api/aircare/orders/').status_code, 404)
        self.assertEqual(self.api.get('/api/manufacturers/').json()['data'][0]['slug'], 'barge-cranes')

    def test_platform_admin_has_no_implicit_business_access(self):
        self.api.force_authenticate(self.platform)
        self.assertEqual(len(self.api.get('/api/manufacturers/').json()['data']), 2)
        self.assertEqual(self.api.get('/api/barge-cranes/orders/').status_code, 404)

    def test_workflow_must_belong_to_manufacturer(self):
        workflow = Workflow.objects.get(manufacturer=self.aircare)
        response = self.api.post('/api/barge-cranes/orders/', {'reference': 'BC-1',
            'customer': 'Customer', 'product': 'Crane', 'workflow': workflow.pk}, format='json')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_advance_audit_and_replay_protection(self):
        response = self.create_order()
        self.assertEqual(response.status_code, 201)
        url = '/api/barge-cranes/orders/%s/advance/' % response.data['id']
        self.assertEqual(self.api.post(url, {'revision': 0}, format='json').data['stage'], 'Quotation')
        self.assertEqual(self.api.post(url, {'revision': 0}, format='json').status_code, 409)
        self.assertEqual(OrderEvent.objects.count(), 2)

    def test_duplicate_reference_and_snapshot(self):
        self.create_order()
        self.assertEqual(self.create_order().status_code, 409)
        workflow = Workflow.objects.get(manufacturer=self.barge)
        workflow.stages = ['Changed']
        workflow.save()
        self.assertEqual(WorkOrder.objects.get().stages[0], 'Enquiry')

    def test_inactive_and_employee_access(self):
        member = Membership.objects.get(user=self.user)
        member.role = 'employee'
        member.save()
        self.assertEqual(self.create_order().status_code, 403)
        member.active = False
        member.save()
        self.assertEqual(self.api.get('/api/barge-cranes/orders/').status_code, 404)

    def test_seed_is_idempotent(self):
        call_command('seed_manufacturers', verbosity=0)
        self.assertEqual(Manufacturer.objects.count(), 2)
        self.assertEqual(Workflow.objects.count(), 2)
