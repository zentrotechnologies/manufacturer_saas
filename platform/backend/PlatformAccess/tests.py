import uuid
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,TransactionTestCase,Client,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Manufacturer,Membership,AccountSession,WorkOrder
from core.testing import licensed_manufacturer
from core.tenancy import set_context,tenant_scope
from .models import Entitlement,Invoice,Payment,Event
from .access import allowed


class SubscriptionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.platform=User.objects.create_superuser(username='subscription-platform',password='Test-Access-749!')
        cls.admin=User.objects.create_user(username='subscription-admin',password='Test-Access-749!')
        cls.employee=User.objects.create_user(username='subscription-employee',password='Test-Access-749!')
        cls.tenant=licensed_manufacturer(name='Subscribed factory',slug='subscribed',industry='Engineering')
        cls.other=licensed_manufacturer(name='Other factory',slug='other-access',industry='Engineering')
        Membership.objects.create(user=cls.admin,manufacturer=cls.tenant,role='admin')
        Membership.objects.create(user=cls.employee,manufacturer=cls.tenant,role='employee')

    def setUp(self):
        self.api=APIClient()
        self.api.force_authenticate(self.platform)
        self.root='/api/Access/subscribed/'

    def login(self,client=None,user='subscription-admin'):
        client=client or Client()
        return client.post('/api/User/login',{'username':user,'password':'Test-Access-749!'},content_type='application/json')

    def invoice(self,due=-1):
        data={'description':'Agreed pilot subscription charge','amount':'100.00','currency':'INR',
            'due_at':(timezone.now()+timedelta(days=due)).isoformat(),'client_request_id':str(uuid.uuid4())}
        result=self.api.post(self.root+'invoices/',data,format='json')
        self.assertEqual(result.status_code,201,result.data)
        return result.data,data

    def action(self,obj,action='issue'):
        result=self.api.post(self.root+f'invoices/{obj["id"]}/actions/',{'action':action,'version':obj['version'],'reason':'Verified contract and invoice details.'},format='json')
        self.assertEqual(result.status_code,200,result.data)
        return result.data

    def payment(self,obj,amount='100.00',**extra):
        data={'version':obj['version'],'client_request_id':str(uuid.uuid4()),'kind':'payment','amount':amount,
            'occurred_at':(timezone.now()-timedelta(minutes=1)).isoformat(),'external_reference':'BANK-TEST-ONLY',
            'reason':'Offline receipt checked against bank statement.',**extra}
        result=self.api.post(self.root+f'invoices/{obj["id"]}/payments/',data,format='json')
        return result,data

    def test_new_manufacturer_defaults_closed_without_invented_dates(self):
        tenant=Manufacturer.objects.create(name='New pending factory',slug='pending-access',industry='Engineering')
        policy=Entitlement.objects.get(manufacturer=tenant)
        self.assertEqual(policy.mode,'setup_required')
        self.assertIsNone(policy.valid_until)
        Membership.objects.filter(user=self.admin).update(active=False)
        Membership.objects.create(user=self.admin,manufacturer=tenant,role='admin')
        self.assertEqual(self.login().status_code,400)
        self.assertFalse(AccountSession.objects.filter(user=self.admin).exists())

    def test_malformed_or_unknown_fields_are_rejected_without_writes(self):
        for payload in [[{'mode':'active'}],42,{'mode':'active','unexpected_admin':True}]:
            self.assertEqual(self.api.patch(self.root+'policy/',payload,format='json').status_code,400)
        self.assertEqual(Entitlement.objects.get(manufacturer=self.tenant).version,0)
        self.assertEqual(Event.objects.count(),0)

    def test_expiry_blocks_login_existing_cookie_and_force_authenticated_api(self):
        browser=Client()
        self.assertEqual(self.login(browser).status_code,200)
        Entitlement.objects.filter(manufacturer=self.tenant).update(valid_until=timezone.now()-timedelta(hours=1))
        self.assertEqual(self.login().status_code,400)
        self.assertEqual(browser.get('/api/workspace/context/').status_code,401)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.get('/api/workspace/subscribed/orders/').status_code,403)

    def test_unpaid_due_invoice_suspends_automatically_and_partial_payment_does_not_restore(self):
        obj,_=self.invoice()
        self.assertEqual(self.login().status_code,200)  # draft never suspends
        obj=self.action(obj)
        self.assertEqual(self.login().status_code,400)
        result,_=self.payment(obj,'40.00')
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(self.login().status_code,400)
        result,_=self.payment(result.data['invoice'],'60.00')
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(self.login().status_code,200)
        self.assertEqual(Invoice.objects.get(pk=obj['id']).paid_amount,Decimal('100.00'))

    def test_future_due_invoice_does_not_block_and_other_tenant_unaffected(self):
        obj,_=self.invoice(due=2)
        self.action(obj)
        self.assertEqual(self.login().status_code,200)
        Entitlement.objects.filter(manufacturer=self.other).update(mode='suspended')
        self.assertTrue(allowed(self.tenant))

    def test_register_history_pagination_search_and_bounds(self):
        obj,data=self.invoice(due=2)
        for number in range(11):
            result=self.api.post(self.root+'invoices/',{**data,'description':f'Membership period {number:02}',
                'client_request_id':str(uuid.uuid4())},format='json')
            self.assertEqual(result.status_code,201,result.data)
        result=self.api.get(self.root+'invoices/?page=2').data
        self.assertEqual((result['count'],len(result['results'])),(12,2))
        result=self.api.get(self.root+'invoices/?search=Membership&page=2').data
        self.assertEqual((result['count'],len(result['results'])),(11,1))
        result=self.api.get(self.root+'history/?page=2').data
        self.assertEqual((result['count'],len(result['results'])),(12,2))
        self.assertEqual(self.api.get(self.root+'invoices/?page_size=10000').status_code,400)

    def test_payment_pagination_and_original_receipt_search(self):
        obj,_=self.invoice(due=2)
        obj=self.action(obj)
        for number in range(12):
            result,_=self.payment(obj,'1.00',external_reference=f'TEST-RECEIPT-{number:02}')
            self.assertEqual(result.status_code,201,result.data)
            obj=result.data['invoice']
        root=self.root+f'invoices/{obj["id"]}/payments/'
        result=self.api.get(root+'?page=2').data
        self.assertEqual((result['count'],len(result['results'])),(12,2))
        result=self.api.get(root+'?unreversed=1&search=TEST-RECEIPT-11').data
        self.assertEqual(result['count'],1)
        self.assertEqual(result['results'][0]['external_reference'],'TEST-RECEIPT-11')

    def test_correction_reverses_once_reblocks_and_does_not_process_refund(self):
        obj,_=self.invoice()
        obj=self.action(obj)
        result,_=self.payment(obj)
        self.assertEqual(result.status_code,201,result.data)
        payment=result.data['payment']
        browser=Client()
        self.assertEqual(self.login(browser).status_code,200)
        result,_=self.payment(result.data['invoice'],kind='reversal',original=payment['id'],
            occurred_at=timezone.now().isoformat(),reason='Incorrect bank receipt was assigned; correcting ledger.')
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(result.data['invoice']['paid_amount'],'0.00')
        self.assertEqual(browser.get('/api/workspace/context/').status_code,401)
        duplicate,_=self.payment(result.data['invoice'],kind='reversal',original=payment['id'],occurred_at=timezone.now().isoformat())
        self.assertEqual(duplicate.status_code,400)
        self.assertEqual(Payment.objects.count(),2)

    def test_payment_replay_and_overpayment_version_and_future_time(self):
        obj,_=self.invoice()
        obj=self.action(obj)
        result,_=self.payment(obj,'101.00')
        self.assertEqual(result.status_code,400)
        result,_=self.payment(obj,occurred_at=(timezone.now()+timedelta(days=1)).isoformat())
        self.assertEqual(result.status_code,400)
        result,data=self.payment(obj,'40.00')
        self.assertEqual(result.status_code,201,result.data)
        replay=self.api.post(self.root+f'invoices/{obj["id"]}/payments/',data,format='json')
        self.assertEqual(replay.status_code,200,replay.data)
        data['amount']='50.00'
        self.assertEqual(self.api.post(self.root+f'invoices/{obj["id"]}/payments/',data,format='json').status_code,409)
        stale,_=self.payment(obj,'10.00')
        self.assertEqual(stale.status_code,409)
        self.assertEqual(Payment.objects.count(),1)

    def test_invoice_create_replay_edit_freeze_and_void_requires_reconciliation(self):
        obj,data=self.invoice()
        replay=self.api.post(self.root+'invoices/',data,format='json')
        self.assertEqual(replay.status_code,200)
        edited=self.api.patch(self.root+f'invoices/{obj["id"]}/',{'description':'Corrected subscription charge',
            'due_at':data['due_at'],'amount':'100.00','currency':'INR','version':0,'reason':'Corrected agreed charge description.'},format='json')
        self.assertEqual(edited.status_code,200,edited.data)
        obj=self.action(edited.data)
        self.assertEqual(self.api.patch(self.root+f'invoices/{obj["id"]}/',{'description':'Bypass'},format='json').status_code,400)
        result,_=self.payment(obj,'50.00')
        void=self.api.post(self.root+f'invoices/{obj["id"]}/actions/',{'action':'void','version':result.data['invoice']['version'],'reason':'Incorrect invoice requires correction.'},format='json')
        self.assertEqual(void.status_code,400)
        reversal,_=self.payment(result.data['invoice'],'50.00',kind='reversal',original=result.data['payment']['id'],occurred_at=timezone.now().isoformat())
        self.action(reversal.data['invoice'],'void')
        self.assertEqual(self.login().status_code,200)

    def test_policy_validation_stale_versions_manual_suspension_and_reactivation(self):
        obj=Entitlement.objects.get(manufacturer=self.tenant)
        payload={'version':obj.version,'mode':'active','plan_name':'Agreed contract',
            'valid_from':timezone.now().isoformat(),'valid_until':(timezone.now()-timedelta(days=1)).isoformat(),'reason':'Actual agreed subscription dates verified.'}
        self.assertEqual(self.api.patch(self.root+'policy/',payload,format='json').status_code,400)
        payload.update(mode='suspended',valid_from=None,valid_until=None)
        self.assertEqual(self.api.patch(self.root+'policy/',payload,format='json').status_code,200)
        self.assertEqual(self.login().status_code,400)
        self.assertEqual(self.api.patch(self.root+'policy/',payload,format='json').status_code,409)
        payload.update(mode='active',version=obj.version+1,valid_from=(timezone.now()-timedelta(days=1)).isoformat(),valid_until=(timezone.now()+timedelta(days=30)).isoformat())
        self.assertEqual(self.api.patch(self.root+'policy/',payload,format='json').status_code,200)
        self.assertEqual(self.login().status_code,200)
        self.assertEqual(Event.objects.filter(action='access_changed').count(),2)

    def test_manufacturer_can_read_own_billing_only_employees_and_business_bypass_denied(self):
        obj,_=self.invoice(due=2)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.get(self.root+'policy/').status_code,200)
        self.assertEqual(self.api.get(self.root+'invoices/').data['count'],1)
        self.assertEqual(self.api.get('/api/Access/other-access/invoices/').status_code,404)
        self.assertEqual(self.api.post(self.root+'invoices/',{},format='json').status_code,403)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.root+'invoices/').status_code,403)
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get('/api/workspace/subscribed/orders/').status_code,404)

    def test_scheduled_period_or_manual_suspension_not_unblocked_by_payment(self):
        Entitlement.objects.filter(manufacturer=self.tenant).update(valid_from=timezone.now()+timedelta(days=2))
        self.assertEqual(self.login().status_code,400)
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='suspended')
        obj,_=self.invoice()
        obj=self.action(obj)
        self.assertEqual(self.payment(obj)[0].status_code,201)
        self.assertEqual(self.login().status_code,400)

    def test_local_pilot_never_grants_production_access(self):
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='local_pilot',valid_from=None,valid_until=None)
        with override_settings(DEBUG=False):self.assertFalse(allowed(self.tenant))
        with override_settings(DEBUG=True,ALLOW_LOCAL_PILOT_ACCESS=True):self.assertTrue(allowed(self.tenant))
        with override_settings(DEBUG=True,ALLOW_LOCAL_PILOT_ACCESS=False):self.assertFalse(allowed(self.tenant))

    def test_all_account_types_blocked_but_platform_administration_retained(self):
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='suspended')
        self.assertEqual(self.login(user='subscription-employee').status_code,400)
        self.assertEqual(self.login(user='subscription-platform').status_code,200)
        explicit=Client().post('/api/User/login',{'username':'subscription-platform','password':'Test-Access-749!','manufacturer':'subscribed'},content_type='application/json')
        self.assertEqual(explicit.status_code,400)

    def test_manufacturer_staff_cannot_use_maintenance_admin_to_bypass_access(self):
        self.admin.is_staff=True
        self.admin.save()
        Entitlement.objects.filter(manufacturer=self.tenant).update(mode='suspended')
        browser=Client()
        response=browser.post('/admin/login/?next=/admin/',{'username':self.admin.username,'password':'Test-Access-749!'})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Platform administrator access required.')
        browser.force_login(self.admin)
        self.assertEqual(browser.get('/admin/').status_code,302)
        browser.force_login(self.platform)
        self.assertEqual(browser.get('/admin/').status_code,200)

    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_restricted_rls_blocks_expired_business_and_isolates_billing_and_audit(self):
        role='access_test_'+uuid.uuid4().hex[:16]
        obj,_=self.invoice(due=2)
        obj=self.action(obj)
        WorkOrder.objects.create(manufacturer=self.tenant,reference='ACCESS-TEST',customer='Test',product='Test',stages=['Enquiry'])
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT ON auth_user, core_membership, core_manufacturer, core_workorder TO {role}')
            cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {role}')
            cursor.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            with tenant_scope(self.admin.pk,self.tenant.pk):
                self.assertEqual(Invoice.objects.count(),1)
                self.assertEqual(WorkOrder.objects.count(),1)
                self.assertEqual(Invoice.objects.update(description='Forbidden'),0)
                self.assertEqual(Event.objects.update(reason='Forbidden'),0)
            with tenant_scope(self.admin.pk,self.other.pk):self.assertEqual(Invoice.objects.count(),0)
            with tenant_scope(self.employee.pk,self.tenant.pk):self.assertEqual(Invoice.objects.count(),0)
            with tenant_scope(self.platform.pk,''):
                with self.assertRaises(DatabaseError),transaction.atomic():
                    Invoice.objects.filter(pk=obj['id']).update(due_at=timezone.now()+timedelta(days=100))
                with self.assertRaises(DatabaseError),transaction.atomic():
                    Event.objects.create(manufacturer=self.other,invoice_id=obj['id'],actor=self.platform,
                        action='forged_cross_tenant',reason='Must not be allowed across manufacturer identities.')
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                with self.assertRaises(DatabaseError),transaction.atomic():
                    Invoice.objects.filter(pk=obj['id']).update(paid_amount=1)
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
            Entitlement.objects.filter(manufacturer=self.tenant).update(valid_until=timezone.now()-timedelta(days=1))
            with connection.cursor() as cursor:cursor.execute(f'SET LOCAL ROLE {role}')
            with tenant_scope(self.admin.pk,self.tenant.pk):self.assertEqual(WorkOrder.objects.count(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


@skipUnless(connection.vendor=='postgresql','PostgreSQL concurrent transactions required')
class ConcurrentSettlementTests(TransactionTestCase):
    def test_two_simultaneous_receipts_cannot_over_settle_or_overwrite_version(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections,close_old_connections
        SubscriptionTests.setUpTestData()
        fixture=SubscriptionTests(methodName='runTest');fixture.setUp()
        obj,_=fixture.invoice(due=2)
        obj=fixture.action(obj)
        payload={'version':obj['version'],'client_request_id':str(uuid.uuid4()),'kind':'payment','amount':'70.00',
            'occurred_at':(timezone.now()-timedelta(minutes=1)).isoformat(),'external_reference':'CONCURRENT-TEST',
            'reason':'Concurrent isolated settlement verification only.'}
        actor=SubscriptionTests.platform.pk
        url=fixture.root+f'invoices/{obj["id"]}/payments/'
        def submit(key):
            close_old_connections()
            try:
                api=APIClient();api.force_authenticate(get_user_model().objects.get(pk=actor))
                return api.post(url,{**payload,'client_request_id':key},format='json').status_code
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(submit,str(uuid.uuid4())) for _ in range(2)]
            statuses=sorted(future.result(timeout=20) for future in futures)
        self.assertEqual(statuses,[201,409])
        self.assertEqual(Invoice.objects.get(pk=obj['id']).paid_amount,Decimal('70.00'))
        self.assertEqual(Payment.objects.count(),1)
