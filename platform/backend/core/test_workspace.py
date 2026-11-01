from core.testing import license_fixture
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, Client
from rest_framework.test import APIClient
from .models import Manufacturer, Membership, Workflow, WorkOrder


class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_manufacturers', verbosity=0)
        User = get_user_model()
        cls.platform = User.objects.create_superuser(username='platform', password='Test-Strong-823!')
        cls.member = User.objects.create_user(username='barge', password='Test-Strong-823!')
        cls.employee = User.objects.create_user(username='employee', password='Test-Strong-823!')
        cls.barge = Manufacturer.objects.get(slug='barge-cranes')
        cls.aircare = Manufacturer.objects.get(slug='aircare')
        license_fixture(cls.barge)
        license_fixture(cls.aircare)
        Membership.objects.create(user=cls.member, manufacturer=cls.barge, role='admin')
        Membership.objects.create(user=cls.employee, manufacturer=cls.barge, role='employee')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.platform)

    def manufacturer_payload(self):
        return {'name': 'Test manufacturer', 'slug': 'test-manufacturer', 'industry': 'Assembly',
            'website': 'https://example.com/', 'workflow_template': 'aircare',
            'admin': {'username': 'new-admin', 'email': 'admin@example.com', 'password': 'A-long-Zebra-9861!'}}

    def test_atomic_manufacturer_and_admin_creation(self):
        response = self.api.post('/api/workspace/manufacturers/', self.manufacturer_payload(), format='json')
        self.assertEqual(response.status_code, 201)
        tenant = Manufacturer.objects.get(slug='test-manufacturer')
        member = Membership.objects.get(manufacturer=tenant)
        self.assertEqual(member.role, 'admin')
        self.assertTrue(member.user.check_password('A-long-Zebra-9861!'))
        self.assertFalse(member.user.is_staff)
        self.assertEqual(Workflow.objects.filter(manufacturer=tenant).count(), 1)
        self.assertNotIn('password', response.json())

    def test_weak_password_creates_nothing(self):
        payload = self.manufacturer_payload()
        payload['admin']['password'] = '123'
        response = self.api.post('/api/workspace/manufacturers/', payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Manufacturer.objects.filter(slug=payload['slug']).exists())
        self.assertFalse(get_user_model().objects.filter(username='new-admin').exists())

    def test_pagination_search_and_bounds(self):
        Manufacturer.objects.bulk_create([Manufacturer(name=f'Factory {n:02}', slug=f'factory-{n}', industry='Assembly') for n in range(27)])
        data = self.api.get('/api/workspace/manufacturers/?search=Factory&page=2&page_size=10').json()['data']
        self.assertEqual(data['count'], 27)
        self.assertEqual(data['pages'], 3)
        self.assertEqual(data['page'], 2)
        self.assertEqual(len(data['results']), 10)
        last = self.api.get('/api/workspace/manufacturers/?search=Factory&page=3&page_size=10').json()['data']
        self.assertEqual(len(last['results']), 7)
        self.assertEqual(self.api.get('/api/workspace/manufacturers/?page_size=9999').status_code, 400)

    def test_configuration_and_business_boundaries(self):
        self.api.force_authenticate(self.member)
        self.assertEqual(self.api.get('/api/workspace/manufacturers/').status_code, 403)
        self.assertEqual(self.api.get('/api/workspace/aircare/accounts/').status_code, 404)
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get('/api/workspace/barge-cranes/orders/').status_code, 404)

    def test_manufacturer_admin_can_create_employee_only(self):
        self.api.force_authenticate(self.member)
        payload = {'username': 'new-employee', 'email': 'employee@example.com', 'password': 'A-long-Zebra-9861!', 'role': 'employee'}
        self.assertEqual(self.api.post('/api/workspace/barge-cranes/accounts/', payload, format='json').status_code, 201)
        self.assertEqual(Membership.objects.get(user__username='new-employee').manufacturer, self.barge)
        payload.update(username='unauthorized-admin', email='another@example.com', role='admin')
        self.assertEqual(self.api.post('/api/workspace/barge-cranes/accounts/', payload, format='json').status_code, 403)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get('/api/workspace/barge-cranes/accounts/').status_code, 403)

    def test_accounts_list_has_no_credentials(self):
        data = self.api.get('/api/workspace/barge-cranes/accounts/').json()['data']
        self.assertEqual(data['count'], 2)
        self.assertNotIn('password', data['results'][0])
        self.assertNotIn('textPassword', data['results'][0])

    def test_inactive_manufacturer_blocks_existing_session(self):
        self.api.patch(f'/api/workspace/manufacturers/{self.barge.pk}/', {'active': False}, format='json')
        self.api.force_authenticate(self.member)
        self.assertEqual(self.api.get('/api/workspace/barge-cranes/orders/').status_code, 404)

    def test_workflows_and_orders_are_paginated_and_scoped(self):
        self.api.force_authenticate(self.member)
        self.assertEqual(self.api.get('/api/workspace/barge-cranes/workflows/').json()['data']['count'], 1)
        self.assertEqual(self.api.get('/api/workspace/aircare/workflows/').status_code, 404)
        WorkOrder.objects.bulk_create([WorkOrder(manufacturer=self.barge, reference=f'BC-{n}', customer='Buyer', product='Crane', stages=['Enquiry']) for n in range(12)])
        WorkOrder.objects.create(manufacturer=self.aircare, reference='AC-1', customer='Private', product='Cooler', stages=['Enquiry'])
        data = self.api.get('/api/workspace/barge-cranes/orders/?page=2').json()['data']
        self.assertEqual(data['count'], 12)
        self.assertEqual(len(data['results']), 2)

    def test_ajax_login_requires_csrf_and_logout_is_post(self):
        client = Client(enforce_csrf_checks=True)
        payload = {'username': 'platform', 'password': 'Test-Strong-823!'}
        self.assertEqual(client.post('/api/session/login/', payload, content_type='application/json').status_code, 403)
        response = client.get('/accounts/login/')
        self.assertEqual(response.status_code, 200)
        list(response.streaming_content)
        token = client.cookies['csrftoken'].value
        response = client.post('/api/session/login/', payload, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get('/api/workspace/context/').status_code, 200)
        self.assertEqual(client.post('/api/workspace/manufacturers/', self.manufacturer_payload(), content_type='application/json').status_code, 403)
        self.assertEqual(client.get('/api/session/logout/').status_code, 405)
        self.assertEqual(client.post('/api/session/logout/', {}, content_type='application/json', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value).status_code, 200)
        self.assertEqual(client.get('/api/workspace/context/').status_code, 401)

    def test_custom_shell_and_invalid_login(self):
        client = Client()
        client.post('/api/User/login', {'username': 'platform', 'password': 'Test-Strong-823!'}, content_type='application/json')
        response = client.get('/')
        self.assertEqual(response.status_code, 200)
        html = b''.join(response.streaming_content).decode()
        self.assertIn('/static/platform/app.js', html)
        self.assertNotIn('{%', html)
        self.assertEqual(client.post('/api/session/login/', {'username': 'platform', 'password': 'wrong'}, content_type='application/json').status_code, 400)
