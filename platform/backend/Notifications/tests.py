import uuid
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch
from django.conf import settings
from django.core import mail
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from core.tenancy import tenant_scope,set_context
import EmployeeRequests.tests as request_fixtures
from EmployeeRequests.models import Event as RequestEvent
from .models import Notice,Delivery,Preference,Attempt,PreferenceEvent
from .services import notify_request
from .worker import drain,claim
from .context import worker_scope


@override_settings(DEBUG=True,NOTIFICATION_EMAIL_ENABLED=True,EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class NotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        request_fixtures.RequestTests.setUpTestData()
        for name in ['tenant','other','worker','manager','second','platform','admin','kind','worker_member','manager_member','second_member']:
            setattr(cls,name,getattr(request_fixtures.RequestTests,name))
    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.worker);self.root='/api/Notifications/people-test/'
    def opt_in(self,user=None):
        self.api.force_authenticate(user or self.manager)
        r=self.api.patch(self.root+'preferences/',{'email_enabled':True,'version':0,'reason':'Opted in to email updates for verified operational requests.'},format='json')
        self.assertEqual(r.status_code,200,r.data);self.api.force_authenticate(self.worker)
    def submit(self):
        root='/api/Requests/people-test/requests/'
        body={'request_type':self.kind.pk,'subject':'Private notification workflow','details':'Private justification must not be copied into notification emails.',
            'start_date':'2026-11-01','end_date':'2026-11-02','reason':'Prepared for notification integration verification.'}
        created=self.api.post(root,body,format='json');self.assertEqual(created.status_code,201,created.data)
        r=self.api.post(root+str(created.data['id'])+'/actions/',{'action':'submit','version':0,'reason':'Submitted for both assigned reporting managers.'},format='json');self.assertEqual(r.status_code,200,r.data)
        event=RequestEvent.objects.get(request_id=r.data['id'],action='submit')
        with tenant_scope(self.worker.pk,self.tenant.pk):notify_request(event)
        return event
    def test_inbox_is_private_paginated_and_read_is_idempotent(self):
        event=self.submit();self.assertEqual(Notice.objects.count(),2);self.assertEqual(Delivery.objects.count(),0)
        self.assertEqual(self.api.get(self.root+'inbox/').data['count'],0)
        self.api.force_authenticate(self.manager);inbox=self.api.get(self.root+'inbox/').data;self.assertEqual(inbox['count'],1);self.assertEqual(inbox['unread_count'],1)
        pk=inbox['results'][0]['id'];url=self.root+f'inbox/{pk}/read/'
        first=self.api.post(url,{},format='json');second=self.api.post(url,{},format='json')
        self.assertEqual(first.data['read_at'],second.data['read_at']);self.assertEqual(self.api.get(self.root+'inbox/?unread=1').data['count'],0)
        self.api.force_authenticate(self.worker);self.assertEqual(self.api.post(url,{},format='json').status_code,404)
    def test_durable_enqueue_is_idempotent_and_rolls_back_with_source(self):
        self.opt_in();event=self.submit();self.assertEqual(Delivery.objects.count(),1)
        with tenant_scope(self.worker.pk,self.tenant.pk):notify_request(event)
        self.assertEqual(Delivery.objects.count(),1)
        if connection.vendor=='postgresql':
            with tenant_scope(self.worker.pk,self.tenant.pk),worker_scope():
                other_notice=Notice.objects.get(request_event=event,recipient=self.second_member)
                with self.assertRaises(DatabaseError),transaction.atomic():
                    Delivery.objects.create(manufacturer=self.tenant,notice=other_notice,address='wrong-recipient@example.com',available_at=timezone.now())
        try:
            with transaction.atomic():self.submit();raise RuntimeError('Fixture rollback')
        except RuntimeError:pass
        self.assertEqual(Notice.objects.count(),2);self.assertEqual(Delivery.objects.count(),1)
    def test_worker_saves_local_email_once_without_private_reason_or_details(self):
        self.opt_in();self.submit();result=drain();self.assertEqual(result['processed'],1)
        self.assertEqual(Delivery.objects.get().status,'local_saved');self.assertEqual(len(mail.outbox),1)
        self.assertNotIn('Private justification',mail.outbox[0].body)
        self.assertIn(self.tenant.name,mail.outbox[0].subject);self.assertIn('Message-ID',mail.outbox[0].extra_headers)
        self.assertEqual(drain()['processed'],0);self.assertEqual(len(mail.outbox),1)
    def test_disabled_transport_does_not_claim_or_send(self):
        self.opt_in();self.submit()
        with override_settings(NOTIFICATION_EMAIL_ENABLED=False):self.assertEqual(drain()['mode'],'disabled')
        obj=Delivery.objects.get();self.assertEqual(obj.status,'pending');self.assertEqual(obj.attempts,0)
    def test_email_change_and_optout_suppress_queued_delivery(self):
        self.opt_in();self.submit();self.manager.email='changed@example.com';self.manager.save(update_fields=['email'])
        drain();obj=Delivery.objects.get();self.assertEqual(obj.status,'skipped');self.assertEqual(obj.last_code,'email_changed');self.assertEqual(len(mail.outbox),0)
    def test_optout_suppresses_queued_delivery(self):
        self.opt_in();self.submit();self.api.force_authenticate(self.manager)
        r=self.api.patch(self.root+'preferences/',{'email_enabled':False,'version':1,'reason':'Disabled future email updates and pending deliveries.'},format='json');self.assertEqual(r.status_code,200,r.data)
        drain();self.assertEqual(Delivery.objects.get().last_code,'opted_out')
    def test_unknown_transport_outcome_requires_explicit_duplicate_acknowledgement(self):
        self.opt_in();self.submit()
        with patch('Notifications.worker.send',side_effect=OSError('Must not persist sensitive transport text')):drain()
        obj=Delivery.objects.get();self.assertEqual(obj.status,'uncertain');self.assertEqual(obj.last_code,'transport_outcome_unknown')
        self.api.force_authenticate(self.admin);body={'version':obj.version,'reason':'Verified the uncertain send outcome before an explicit retry.'}
        url=self.root+f'deliveries/{obj.pk}/retry/'
        self.assertEqual(self.api.post(url,body,format='json').status_code,409)
        r=self.api.post(url,{**body,'accept_duplicate_risk':True},format='json');self.assertEqual(r.status_code,200,r.data)
        self.assertNotIn('sensitive',str(list(Attempt.objects.values())))
        drain();self.assertEqual(Delivery.objects.get().status,'local_saved')
    def test_expired_claim_is_uncertain_never_automatically_sent_again(self):
        self.opt_in();self.submit();pk,lease=claim()
        # Simulate time passing instead of mutating guarded lease identity.
        with patch('Notifications.worker.timezone.now',return_value=timezone.now()+timedelta(minutes=4)),override_settings(NOTIFICATION_EMAIL_ENABLED=False):
            self.assertEqual(drain()['mode'],'disabled')
        self.assertEqual(Delivery.objects.get().status,'uncertain');self.assertEqual(drain()['processed'],0)
    def test_safe_nonacceptance_retries_with_backoff_then_stops(self):
        self.opt_in();self.submit()
        with patch('Notifications.worker.send',return_value=False):
            for n in range(8):
                with patch('Notifications.worker.timezone.now',return_value=timezone.now()+timedelta(hours=n+1)):drain(limit=1)
        obj=Delivery.objects.get();self.assertEqual(obj.status,'failed');self.assertEqual(obj.attempts,8)
    def test_queue_admin_permissions_preferences_version_and_no_raw_address(self):
        self.opt_in();self.submit();self.assertEqual(self.api.get(self.root+'deliveries/').status_code,403)
        self.api.force_authenticate(self.manager)
        self.assertEqual(self.api.patch(self.root+'preferences/',{'version':0,'email_enabled':True,'reason':'Stale preference change must be rejected.'},format='json').status_code,409)
        self.api.force_authenticate(self.admin);r=self.api.get(self.root+'deliveries/');self.assertEqual(r.status_code,200,r.data)
        self.assertNotIn(self.manager.email,str(r.data));self.assertNotIn('address',str(r.data));self.assertNotIn('lease',str(r.data))
        self.api.force_authenticate(self.platform);self.assertEqual(self.api.get(self.root+'inbox/').status_code,404)
    def test_source_event_never_depends_on_broker_publish(self):
        self.opt_in()
        with patch('Notifications.tasks.drain_outbox.delay',side_effect=OSError('Broker offline')) as publish:
            self.submit();publish.assert_not_called()
        self.assertEqual(Delivery.objects.count(),1)
    def test_resolved_review_is_suppressed(self):
        self.opt_in();event=self.submit();self.api.force_authenticate(self.manager)
        response=self.api.post(f'/api/Requests/people-test/requests/{event.request_id}/actions/',{'version':1,'action':'approve','reason':'Reviewed the full request before notification delivery.'},format='json')
        self.assertEqual(response.status_code,200,response.data);drain();self.assertEqual(Delivery.objects.get().last_code,'source_resolved')
    def test_removed_reporting_manager_is_not_sent_review_email(self):
        from People.models import ReportingLine
        self.opt_in();self.submit()
        ReportingLine.objects.filter(manager=self.manager_member,active=True).update(active=False,ended_at=timezone.now())
        drain();self.assertEqual(Delivery.objects.get().last_code,'manager_unassigned')
        self.assertEqual(len(mail.outbox),0)
    def test_deactivated_recipient_is_suppressed(self):
        self.opt_in();self.submit()
        member=self.manager_member;member.active=False;member.save(update_fields=['active'])
        drain();self.assertEqual(Delivery.objects.get().last_code,'access_unavailable')
        self.assertEqual(len(mail.outbox),0)
    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_runtime_outbox_scope_recipient_isolation_and_immutable_history(self):
        self.opt_in();event=self.submit();role='notifications_test_'+uuid.uuid4().hex[:12]
        with connection.cursor() as c:
            c.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS');c.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            c.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {role}');c.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}');c.execute(f'SET LOCAL ROLE {role}')
        try:
            set_context();self.assertEqual(Notice.objects.count(),0);self.assertEqual(Delivery.objects.count(),0)
            with tenant_scope(self.worker.pk,self.tenant.pk):self.assertEqual(Notice.objects.count(),0)
            with tenant_scope(self.manager.pk,self.tenant.pk):
                self.assertEqual(Notice.objects.count(),1)
                with self.assertRaises(DatabaseError),transaction.atomic():Notice.objects.update(title='Tampered')
                self.assertEqual(Attempt.objects.update(reason='Tampered'),0)
                self.assertEqual(Delivery.objects.all().delete()[0],0)
                with self.assertRaises(DatabaseError),transaction.atomic():
                    PreferenceEvent.objects.create(manufacturer=self.tenant,recipient=self.manager_member,actor=self.worker,
                        email_enabled=True,version=999,reason='A forged preference actor must be rejected.')
            # Background queue access does not expose private source tables.
            set_context()
            with worker_scope():self.assertEqual(Delivery.objects.count(),1);self.assertEqual(RequestEvent.objects.count(),0)
            self.assertEqual(drain()['processed'],1)
        finally:
            with connection.cursor() as c:c.execute('RESET ROLE')


@override_settings(DEBUG=True,NOTIFICATION_EMAIL_ENABLED=True,EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LocalCeleryWorkerTests(TransactionTestCase):
    def test_real_celery_worker_processes_durable_queue_via_local_transport(self):
        import time
        from celery import Celery
        from celery.contrib.testing.worker import start_worker
        from django.db import connections
        from Notifications.tasks import drain_outbox
        request_fixtures.RequestTests.setUpTestData()
        fixture=NotificationTests(methodName='runTest')
        for name in ['tenant','worker','manager','kind']:
            setattr(fixture,name,getattr(request_fixtures.RequestTests,name))
        fixture.setUp();fixture.opt_in();fixture.submit()
        app=Celery('notification_local_verification',broker='memory://')
        app.conf.update(task_serializer='json',accept_content=['json'],task_ignore_result=True)
        @app.task(name='notification_local_verification.drain',ignore_result=True)
        def actual_task():
            try:return drain_outbox.run()
            finally:connections['default'].close()
        with start_worker(app,perform_ping_check=False,pool='solo',loglevel='ERROR',shutdown_timeout=10):
            actual_task.delay()
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                if Delivery.objects.get().status=='local_saved':break
                time.sleep(.1)
            self.assertEqual(Delivery.objects.get().status,'local_saved')
        app.close()
