from django.db import IntegrityError, transaction
from datetime import datetime, timedelta, timezone
import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from .models import AccountSession, Membership
from core.testing import licensed_manufacturer


class JWTAuthenticationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='jwt-user', password='A-strong-pass-298!')
        tenant=licensed_manufacturer(name='JWT factory',slug='jwt-factory',industry='Manufacturing')
        Membership.objects.create(user=cls.user,manufacturer=tenant,role='admin')

    def sign_in(self, client):
        return client.post('/api/User/login', {'username': 'jwt-user', 'password': 'A-strong-pass-298!'}, content_type='application/json')

    def test_email_login_is_case_insensitive_and_trims_spaces(self):
        self.user.email = 'worker@example.com'
        self.user.save(update_fields=['email'])
        response = Client().post('/api/User/login', {
            'username': ' WORKER@EXAMPLE.COM ', 'password': 'A-strong-pass-298!'}, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['username'], 'jwt-user')

    def test_duplicate_email_cannot_select_an_arbitrary_account(self):
        self.user.email = 'duplicate@example.com'
        self.user.save(update_fields=['email'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            get_user_model().objects.create_user(username='second-user', email='duplicate@example.com', password='A-strong-pass-298!')
        response = Client().post('/api/User/login', {
            'username': 'duplicate@example.com', 'password': 'A-strong-pass-298!'}, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AccountSession.objects.get().user_id, self.user.pk)

    def test_email_username_collision_cannot_select_an_arbitrary_account(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            get_user_model().objects.create_user(username='other', email='jwt-user', password='A-strong-pass-298!')
        self.assertEqual(self.sign_in(Client()).status_code, 200)

    def test_email_login_rejects_inactive_user(self):
        self.user.email = 'inactive@example.com'
        self.user.is_active = False
        self.user.save()
        response = Client().post('/api/User/login', {
            'username': 'inactive@example.com', 'password': 'A-strong-pass-298!'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_login_cookie_and_bearer(self):
        client = Client()
        response = self.sign_in(client)
        self.assertEqual(response.status_code, 200)
        cookie = client.cookies[settings.JWT_COOKIE_NAME]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertNotIn('sessionid', response.cookies)
        token = response.json()['data']['token']
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'], audience='manufacturing-api', issuer='zentro-manufacturing')
        self.assertIn('exp', claims)
        bearer_client = Client()
        self.assertEqual(bearer_client.get('/api/workspace/context/', HTTP_AUTHORIZATION='Bearer ' + token).status_code, 200)
        self.assertEqual(client.get('/').status_code, 200)

    def test_second_login_revokes_first_device(self):
        first, second = Client(), Client()
        self.sign_in(first)
        self.sign_in(second)
        self.assertEqual(first.get('/api/workspace/context/').status_code, 401)
        self.assertEqual(first.get('/').status_code, 302)
        self.assertEqual(second.get('/api/workspace/context/').status_code, 200)

    def test_logout_revokes_copied_token(self):
        client = Client()
        token = self.sign_in(client).json()['data']['token']
        self.assertEqual(client.post('/api/User/logout').status_code, 200)
        self.assertEqual(Client().get('/api/workspace/context/', HTTP_AUTHORIZATION='Bearer ' + token).status_code, 401)

    def test_expired_tampered_and_inactive_tokens_fail(self):
        client = Client()
        token = self.sign_in(client).json()['data']['token']
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'], audience='manufacturing-api')
        payload['exp'] = datetime.now(timezone.utc) - timedelta(seconds=1)
        expired = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')
        self.assertEqual(Client().get('/api/workspace/context/', HTTP_AUTHORIZATION='Bearer ' + expired).status_code, 401)
        self.assertEqual(Client().get('/api/workspace/context/', HTTP_AUTHORIZATION='Bearer invalid.token.here').status_code, 401)
        self.user.is_active = False
        self.user.save()
        self.assertEqual(client.get('/api/workspace/context/').status_code, 401)

    def test_admin_session_alone_does_not_authenticate_business_api(self):
        client = Client()
        client.force_login(self.user)
        self.assertEqual(client.get('/api/workspace/context/').status_code, 401)

    def test_cookie_jwt_write_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get('/accounts/login/')
        list(response.streaming_content)
        token = client.cookies['csrftoken'].value
        response = client.post('/api/User/login', {'username': 'jwt-user', 'password': 'A-strong-pass-298!'}, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.post('/api/workspace/barge-cranes/accounts/', {}, content_type='application/json').status_code, 403)
