import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient
from core.testing import licensed_manufacturer
from core.models import Membership
from core.redirects import login_destination


class LoginDestinationTests(SimpleTestCase):
    def test_existing_frontend_paths_keep_query_and_fragment(self):
        for destination in ['/', '/commercial/?manufacturer=barge&document=12',
                            '/journals/?manufacturer=aircare#history', '/attendance/',
                            '/journal-print/?manufacturer=aircare&journal=12&version=0']:
            with self.subTest(destination=destination):
                self.assertEqual(login_destination(destination), destination)

    def test_external_disguised_api_admin_login_logout_and_unknown_paths_fall_back(self):
        for destination in [None, 1, [], 'https://example.test/', '//example.test/',
                            '/\\example.test/', '/%2f%2fexample.test/', '/commercial/../admin/',
                            '/api/workspace/context/', '/admin/', '/accounts/logout/',
                            '/accounts/login/?next=/', '/m/aircare/login/', '/missing/',
                            '/commercial/\r\nLocation: https://example.test/', '/?q=\x00', '/'+'x'*2048]:
            with self.subTest(destination=destination):
                self.assertEqual(login_destination(destination, '/?manufacturer=aircare'), '/?manufacturer=aircare')


class LoginDestinationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='return-user', password='Synthetic-Test-741!')
        cls.tenant = licensed_manufacturer(name='Return factory', slug='return-factory', industry='Manufacturing')
        Membership.objects.create(user=cls.user, manufacturer=cls.tenant, role='admin')

    def test_password_login_returns_same_safe_destination_in_both_compatible_envelopes(self):
        client = APIClient()
        target = '/commercial/?manufacturer=return-factory&document=12'
        result = client.post('/api/User/login', {'username':self.user.username, 'password':'Synthetic-Test-741!',
                             'manufacturer':self.tenant.slug, 'next':target}, format='json')
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['redirect'], target)
        self.assertEqual(result.json()['data']['redirect'], target)
        bad = client.post('/api/User/login', {'username':self.user.username, 'password':'Synthetic-Test-741!',
                          'manufacturer':self.tenant.slug, 'next':'//example.test/'}, format='json')
        self.assertEqual(bad.status_code, 200)
        self.assertEqual(bad.json()['data']['redirect'], '/?manufacturer=return-factory')

    def test_otp_view_applies_return_only_after_success_without_changing_verification_inputs(self):
        client = APIClient()
        values = {'challenge':str(uuid.uuid4()), 'purpose':'login', 'code':'123456', 'next':'/production/?manufacturer=return-factory'}
        with patch('Identity.views.services.verify_code', return_value=({'token':'synthetic-test-token','redirect':'/'}, 200)) as verify:
            result = client.post('/api/Identity/verify/', values, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['redirect'], values['next'])
        self.assertNotIn('next', verify.call_args.args[0])
        with patch('Identity.views.services.verify_code', return_value=({'detail':'Invalid code.'}, 400)):
            failed = client.post('/api/Identity/verify/', values, format='json')
        self.assertEqual(failed.status_code, 400)
        self.assertNotIn('redirect', failed.data)
