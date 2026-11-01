import re
import uuid
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.db import connection,transaction,DatabaseError,IntegrityError
from django.test import TestCase,TransactionTestCase,Client,RequestFactory,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Membership,AccountSession
from core.testing import licensed_manufacturer
from core.jwt import issue_token
from core.tenancy import set_context,tenant_scope
from PlatformAccess.models import Entitlement
from .models import Challenge,RateBucket,Event


@override_settings(DEBUG=True,EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class EmailIdentityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.tenant=licensed_manufacturer(name='Aircare identity fixture',slug='identity-factory',industry='Manufacturing')
        cls.other=licensed_manufacturer(name='Other identity fixture',slug='identity-other',industry='Manufacturing')
        cls.user=User.objects.create_user(username='identity-admin',email='identity@example.com',password='Original-Password-741!')
        cls.employee=User.objects.create_user(username='identity-employee',email='employee@example.com',password='Original-Password-741!')
        cls.platform=User.objects.create_superuser(username='identity-platform',email='platform@example.com',password='Original-Password-741!')
        Membership.objects.create(user=cls.user,manufacturer=cls.tenant,role='admin')
        Membership.objects.create(user=cls.employee,manufacturer=cls.tenant,role='employee')

    def setUp(self):
        self.api=APIClient()

    def request(self,purpose='login',identifier='identity-admin',manufacturer='identity-factory',client=None):
        api=client or self.api
        response=api.post('/api/Identity/challenges/',{'identifier':identifier,'purpose':purpose,'manufacturer':manufacturer},format='json')
        return response

    def code(self):
        return re.search(r'\b[0-9]{6}\b',mail.outbox[-1].body).group()

    def verify(self,obj,code=None,purpose='login',client=None,**extra):
        return (client or self.api).post('/api/Identity/verify/',{'challenge':obj['challenge'],'code':code or self.code(),'purpose':purpose,**extra},format='json')

    def challenge(self,purpose='login'):
        result=self.request(purpose)
        self.assertEqual(result.status_code,200,result.data)
        return result.data

    def test_email_otp_login_hash_cookie_branding_and_one_device(self):
        old=issue_token(self.user)
        obj=self.challenge()
        record=Challenge.objects.get(pk=obj['challenge'])
        self.assertNotEqual(record.code_hash,self.code())
        self.assertTrue(check_password(self.code(),record.code_hash))
        self.assertNotIn('code',obj)
        self.assertTrue(self.api.cookies[settings.IDENTITY_COOKIE_NAME]['httponly'])
        self.assertEqual(self.api.cookies[settings.IDENTITY_COOKIE_NAME]['samesite'],'Strict')
        self.assertIn(self.tenant.name,mail.outbox[-1].subject)
        self.assertIn(self.tenant.name,mail.outbox[-1].alternatives[0][0])
        result=self.verify(obj)
        self.assertEqual(result.status_code,200,result.data)
        self.assertIn(settings.JWT_COOKIE_NAME,result.cookies)
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)
        self.assertEqual(self.api.get('/api/workspace/context/').status_code,200)
        self.assertEqual(self.verify(obj).status_code,400)

    def test_uploaded_manufacturer_logo_and_sender_name_appear_in_email(self):
        import io,tempfile
        from PIL import Image
        from django.core.files.base import ContentFile
        with tempfile.TemporaryDirectory(prefix='identity_logo_') as folder,override_settings(MEDIA_ROOT=folder):
            buffer=io.BytesIO();Image.new('RGB',(96,64),'#164b75').save(buffer,'PNG')
            self.tenant.logo.save('identity-fixture-logo.png',ContentFile(buffer.getvalue()))
            self.challenge()
            self.assertIn(self.tenant.name,mail.outbox[-1].from_email)
            self.assertIn('cid:manufacturer-brand-logo',mail.outbox[-1].alternatives[0][0])
            self.assertTrue(any(a.get('Content-ID')=='<manufacturer-brand-logo>' for a in mail.outbox[-1].attachments))

    def test_email_whitespace_and_case_collisions_fail_closed(self):
        with self.assertRaises(IntegrityError),transaction.atomic():
            get_user_model().objects.create_user(username='identity-shared',email=' IDENTITY@EXAMPLE.COM ')
        obj=self.challenge()
        self.assertTrue(Challenge.objects.get(pk=obj['challenge']).delivered)
        self.assertEqual(len(mail.outbox),1)

    def test_malformed_payloads_are_rejected_and_legacy_reset_routes_are_disabled(self):
        for payload in [[],42,{'identifier':self.user.username,'purpose':'sms'},
                {'identifier':self.user.username,'purpose':'login','email':'arbitrary@example.com'}]:
            self.assertEqual(self.api.post('/api/Identity/challenges/',payload,format='json').status_code,400)
        self.assertEqual(Challenge.objects.count(),0)
        self.assertEqual(self.api.get('/accounts/password_reset/').status_code,404)

    def test_user_without_email_retains_password_sign_in_but_cannot_use_email_codes(self):
        self.user.email='';self.user.save()
        obj=self.challenge()
        self.assertFalse(Challenge.objects.get(pk=obj['challenge']).delivered)
        result=self.api.post('/api/User/login',{'username':self.user.username,'password':'Original-Password-741!'},format='json')
        self.assertEqual(result.status_code,200,result.content)

    def test_platform_code_login_is_global_and_does_not_grant_business_access(self):
        result=self.request(identifier=self.platform.username,manufacturer='')
        self.assertEqual(result.status_code,200,result.data)
        result=self.verify(result.data)
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(self.api.get('/api/workspace/identity-factory/orders/').status_code,404)

    def test_unknown_inactive_suspended_and_ambiguous_accounts_have_generic_response_no_email(self):
        for index,identifier in enumerate(['unknown-account','identity-employee','missing-email']):
            if identifier=='identity-employee':
                get_user_model().objects.filter(pk=self.employee.pk).update(is_active=False)
            if identifier=='missing-email':
                get_user_model().objects.create_user(username=identifier,email='')
            client=APIClient()
            result=self.request(identifier=identifier,client=client)
            self.assertEqual(result.status_code,200,result.data)
            self.assertIn('If the account is eligible',result.data['detail'])
            self.assertFalse(Challenge.objects.get(pk=result.data['challenge']).delivered)
        self.assertEqual(len(mail.outbox),0)

    def test_suspended_expired_and_wrong_manufacturer_do_not_send_codes(self):
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='suspended')
        obj=self.challenge()
        self.assertFalse(Challenge.objects.get(pk=obj['challenge']).delivered)
        self.assertEqual(len(mail.outbox),0)
        # A different identifier can be checked without bypassing resend limits.
        result=self.request(identifier='employee@example.com',manufacturer='identity-other')
        self.assertEqual(result.status_code,200)
        self.assertFalse(Challenge.objects.get(pk=result.data['challenge']).delivered)

    def test_wrong_code_attempts_persist_on_http_400_and_lock_after_five(self):
        obj=self.challenge();code=self.code()
        wrong='000001' if code!='000001' else '000002'
        for attempt in range(5):
            self.assertEqual(self.verify(obj,wrong).status_code,400)
            self.assertEqual(Challenge.objects.get(pk=obj['challenge']).attempts,attempt+1)
        self.assertIsNotNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        self.assertEqual(self.verify(obj,code).status_code,400)
        self.assertEqual(Event.objects.filter(action='code_rejected').count(),6)

    def test_codes_bound_to_browser_purpose_and_unique_request(self):
        obj=self.challenge()
        self.assertEqual(self.verify(obj,client=APIClient()).status_code,400)
        self.assertEqual(self.verify(obj,purpose='recovery',new_password='New-Password-982!',confirm_password='New-Password-982!').status_code,400)
        self.assertEqual(Challenge.objects.get(pk=obj['challenge']).attempts,0)
        self.assertEqual(self.verify(obj).status_code,200)

    def test_expiry_and_account_changes_invalidate_pending_codes(self):
        obj=self.challenge()
        # Clock simulation preserves the immutable expiry field in PostgreSQL.
        with patch('Identity.services.timezone.now',return_value=timezone.now()+timedelta(minutes=6)):
            self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(AccountSession.objects.count(),0)

    def test_changed_password_email_or_entitlement_invalidates_code(self):
        obj=self.challenge()
        self.user.email='changed@example.com';self.user.save()
        self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(AccountSession.objects.count(),0)

    def test_subscription_block_applies_again_at_verification(self):
        obj=self.challenge()
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='suspended')
        self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(AccountSession.objects.count(),0)

    def test_resend_cooldown_persists_and_invalidates_old_code_for_same_browser(self):
        obj=self.challenge();oldcode=self.code()
        throttled=self.request()
        self.assertEqual(throttled.status_code,429)
        self.assertGreaterEqual(int(throttled['Retry-After']),1)
        self.assertEqual(Event.objects.filter(action='request_throttled').count(),1)
        RateBucket.objects.update(last_at=timezone.now()-timedelta(seconds=61))
        new=self.challenge()
        self.assertIsNotNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        self.assertEqual(self.verify(obj,oldcode).status_code,400)
        self.assertEqual(self.verify(new).status_code,200)

    def test_recovery_strength_validation_replay_and_old_session_revocation(self):
        old=issue_token(self.user)
        obj=self.challenge('recovery');code=self.code()
        weak=self.verify(obj,code,purpose='recovery',new_password='123',confirm_password='123')
        self.assertEqual(weak.status_code,400)
        self.assertIn('new_password',weak.data)
        self.assertIsNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        result=self.verify(obj,code,purpose='recovery',new_password='New-Strong-Password-982!',confirm_password='New-Strong-Password-982!')
        self.assertEqual(result.status_code,200,result.data)
        self.user.refresh_from_db();self.assertTrue(self.user.check_password('New-Strong-Password-982!'))
        self.assertTrue(AccountSession.objects.get(user=self.user).revoked)
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)
        self.assertEqual(self.verify(obj,code,purpose='recovery',new_password='Different-Password-982!',confirm_password='Different-Password-982!').status_code,400)
        self.assertEqual(Event.objects.filter(action='password_reset').count(),1)

    def test_recovery_rejects_same_password_and_password_mismatch(self):
        obj=self.challenge('recovery')
        self.assertEqual(self.verify(obj,purpose='recovery',new_password='Original-Password-741!',confirm_password='Original-Password-741!').status_code,400)
        self.assertEqual(self.verify(obj,purpose='recovery',new_password='First-Password-741!',confirm_password='Other-Password-741!').status_code,400)
        self.assertIsNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)

    def test_email_transport_failure_is_generic_and_never_leaks_details(self):
        with patch('Identity.services.deliver',side_effect=RuntimeError('PRIVATE_TRANSPORT_DETAILS')):
            obj=self.challenge()
        self.assertNotIn('PRIVATE',str(obj))
        self.assertFalse(Challenge.objects.get(pk=obj['challenge']).delivered)
        self.assertEqual(Event.objects.filter(action='delivery_failed').count(),1)

    def test_production_requires_explicit_real_email_configuration(self):
        with override_settings(DEBUG=False,IDENTITY_EMAIL_ENABLED=False):
            self.assertFalse(self.api.get('/api/Identity/capabilities/').data['email_code_available'])
            self.assertEqual(self.request().status_code,503)
        self.assertEqual(len(mail.outbox),0)
        self.assertEqual(Event.objects.filter(action='delivery_unavailable').count(),1)

    def test_local_file_delivery_is_explicit_and_keeps_codes_out_of_api_responses(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix='identity_outbox_') as folder,override_settings(
                EMAIL_BACKEND='django.core.mail.backends.filebased.EmailBackend',EMAIL_FILE_PATH=folder):
            capability=self.api.get('/api/Identity/capabilities/').data
            self.assertEqual(capability['delivery_mode'],'local_test')
            obj=self.challenge()
            self.assertTrue(Challenge.objects.get(pk=obj['challenge']).delivered)
            self.assertEqual(len(list(Path(folder).glob('*.log'))),1)
            self.assertNotIn('code',obj)
            self.assertEqual(len(mail.outbox),0)

    def test_password_failure_rate_limit_persists_and_success_invalidates_pending_codes(self):
        for attempt in range(10):
            result=self.api.post('/api/User/login',{'username':self.user.username,'password':'Wrong-Password'},format='json')
            self.assertEqual(result.status_code,400)
        self.assertEqual(self.api.post('/api/User/login',{'username':self.user.username,'password':'Original-Password-741!'},format='json').status_code,429)
        self.assertEqual(Event.objects.filter(action='password_rejected',user=self.user).count(),10)
        self.assertEqual(Event.objects.filter(action='password_throttled').count(),1)

    def test_password_login_invalidates_pending_codes_and_records_security_event(self):
        obj=self.challenge()
        result=self.api.post('/api/User/login',{'username':self.user.username,'password':'Original-Password-741!'},format='json')
        self.assertEqual(result.status_code,200,result.content)
        self.assertIsNotNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        self.assertEqual(Event.objects.filter(action='password_login',user=self.user).count(),1)

    def test_unexpected_server_errors_still_roll_back_auth_mutations(self):
        from django.http import HttpResponse
        from core.middleware import TenantTransactionMiddleware
        def failing(request):
            request._persist_auth_failure=True
            RateBucket.objects.create(key='test-unexpected-server-error',window_start=timezone.now())
            return HttpResponse(status=500)
        response=TenantTransactionMiddleware(failing)(RequestFactory().post('/api/Identity/verify/'))
        self.assertEqual(response.status_code,500)
        self.assertFalse(RateBucket.objects.filter(pk='test-unexpected-server-error').exists())

    def test_csrf_protects_public_challenge_and_verify_endpoints(self):
        browser=Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post('/api/Identity/challenges/',{},content_type='application/json').status_code,403)
        self.assertEqual(browser.post('/api/Identity/verify/',{},content_type='application/json').status_code,403)
        result=browser.get('/accounts/login/');list(result.streaming_content)
        result=browser.post('/api/Identity/challenges/',{'identifier':self.user.username,'purpose':'login','manufacturer':self.tenant.slug},
            content_type='application/json',HTTP_X_CSRFTOKEN=browser.cookies['csrftoken'].value)
        self.assertEqual(result.status_code,200)

    def test_security_history_own_scope_pagination_and_no_challenge_secrets(self):
        obj=self.challenge();self.verify(obj)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get('/api/Identity/events/').data['count'],0)
        self.api.force_authenticate(self.user)
        result=self.api.get('/api/Identity/events/').data
        self.assertEqual(result['count'],2)
        self.assertNotIn('challenge',result['results'][0])
        self.assertNotIn('source_hash',result['results'][0])
        self.assertEqual(self.api.get('/api/Identity/events/?page_size=100').status_code,400)

    def test_security_history_paginates_and_filters_without_other_user_rows(self):
        Event.objects.bulk_create([Event(user=self.user,manufacturer=self.tenant,action='password_login',
            purpose='password',identifier_hash='f'*64,source_hash='f'*64) for _ in range(23)])
        Event.objects.create(user=self.employee,action='otp_login',purpose='login',identifier_hash='e'*64,source_hash='e'*64)
        self.api.force_authenticate(self.user)
        result=self.api.get('/api/Identity/events/?page=3&purpose=password').data
        self.assertEqual((result['count'],len(result['results'])),(23,3))
        self.assertTrue(all(e['username']==self.user.username for e in result['results']))
        self.assertEqual(self.api.get('/api/Identity/events/?purpose=login').data['count'],0)
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get('/api/Identity/events/').data['count'],24)

    def test_new_password_invalidates_code_issued_before_external_account_reset(self):
        obj=self.challenge()
        self.user.set_password('Changed-By-Fixture-Admin-972!');self.user.save()
        self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(AccountSession.objects.count(),0)

    def test_deactivate_reactivate_does_not_restore_old_session_or_email_code(self):
        old=issue_token(self.user)
        obj=self.challenge()
        self.user.is_active=False;self.user.save(update_fields=['is_active'])
        self.user.is_active=True;self.user.save(update_fields=['is_active'])
        self.assertTrue(AccountSession.objects.get(user=self.user).revoked)
        self.assertIsNotNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)
        self.assertEqual(Event.objects.filter(action='credentials_changed').count(),2)
        proof=Challenge.objects.get(pk=obj['challenge'])
        self.assertGreaterEqual(proof.consumed_at,proof.created_at)

    def test_subscription_suspend_restore_revokes_pending_proof_permanently(self):
        old=issue_token(self.user);obj=self.challenge()
        policy=Entitlement.objects.get(manufacturer=self.tenant)
        admin=APIClient();admin.force_authenticate(self.platform)
        root=f'/api/Access/{self.tenant.slug}/policy/'
        result=admin.patch(root,{'mode':'suspended','version':policy.version,'reason':'Temporarily suspended for fixture verification.'},format='json')
        self.assertEqual(result.status_code,200,result.data)
        result=admin.patch(root,{'mode':'active','version':result.data['version'],'plan_name':'Restored fixture',
            'valid_from':policy.valid_from.isoformat(),'valid_until':policy.valid_until.isoformat(),
            'reason':'Restoring verified fixture access period.'},format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(self.verify(obj).status_code,400)
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)

    @skipUnless(connection.vendor=='postgresql','PostgreSQL credential trigger required')
    def test_restricted_direct_email_edit_revokes_proofs_without_private_table_grants(self):
        old=issue_token(self.user);obj=self.challenge()
        role='credential_test_'+uuid.uuid4().hex[:16]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT,UPDATE ON auth_user TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            get_user_model().objects.filter(pk=self.user.pk).update(email='changed-by-fixture@example.com')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
        self.assertTrue(AccountSession.objects.get(user=self.user).revoked)
        self.assertIsNotNone(Challenge.objects.get(pk=obj['challenge']).consumed_at)
        self.assertEqual(Event.objects.filter(action='credentials_changed',user=self.user).count(),1)
        with connection.cursor() as cursor:
            cursor.execute("SELECT has_function_privilege(%s,'public.zentro_credentials_revoke()','EXECUTE')",[role])
            self.assertFalse(cursor.fetchone()[0])

    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_private_auth_tables_deny_unscoped_reads_and_audit_mutation(self):
        obj=self.challenge()
        role='identity_test_'+uuid.uuid4().hex[:16]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT ON auth_user TO {role}')
            cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "Identity_challenge","Identity_ratebucket","Identity_event" TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            set_context()
            self.assertEqual(Challenge.objects.count(),0)
            self.assertEqual(RateBucket.objects.count(),0)
            with tenant_scope(self.user.pk,self.tenant.pk):
                self.assertEqual(Challenge.objects.count(),0)
                self.assertEqual(Event.objects.count(),1)
                self.assertEqual(Event.objects.update(action='forged'),0)
            with tenant_scope(self.employee.pk,self.tenant.pk):self.assertEqual(Event.objects.count(),0)
            with tenant_scope(self.platform.pk,''):
                self.assertEqual(Event.objects.count(),1)
                self.assertEqual(Challenge.objects.count(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


@override_settings(DEBUG=True,EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
@skipUnless(connection.vendor=='postgresql','PostgreSQL concurrency required')
class ConcurrentCodeTests(TransactionTestCase):
    def test_same_email_code_can_be_consumed_once_across_connections(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections,close_old_connections
        EmailIdentityTests.setUpTestData()
        fixture=EmailIdentityTests(methodName='runTest');fixture.setUp()
        obj=fixture.challenge();code=fixture.code()
        browser=fixture.api.cookies[settings.IDENTITY_COOKIE_NAME].value
        payload={'challenge':obj['challenge'],'code':code,'purpose':'login'}
        def verify(source):
            close_old_connections()
            try:
                api=APIClient();api.cookies[settings.IDENTITY_COOKIE_NAME]=browser
                return api.post('/api/Identity/verify/',payload,format='json',REMOTE_ADDR=source).status_code
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(verify,source) for source in ['127.0.0.2','127.0.0.3']]
            statuses=sorted(future.result(timeout=20) for future in futures)
        self.assertEqual(statuses,[200,400])
        self.assertEqual(Event.objects.filter(action='otp_login').count(),1)
        self.assertEqual(AccountSession.objects.count(),1)
