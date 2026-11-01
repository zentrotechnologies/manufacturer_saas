import uuid
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Membership
from core.tenancy import set_context,tenant_scope
import People.tests as people_fixtures
from People.models import ReportingLine,Profile
from .models import Request,RequestType,Approver,Event


class RequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        people_fixtures.PeopleTests.setUpTestData()
        for name in ['tenant','other','admin','worker','manager','platform','admin_member','worker_member','manager_member','worker_profile']:
            setattr(cls,name,getattr(people_fixtures.PeopleTests,name))
        cls.second=get_user_model().objects.create_user(username='request-second-manager',password='Second-Manager-741!')
        cls.second_member=Membership.objects.create(manufacturer=cls.tenant,user=cls.second,role='employee')
        for member in [cls.manager_member,cls.second_member]:
            ReportingLine.objects.create(manufacturer=cls.tenant,employee=cls.worker_profile,manager=member,assigned_by=cls.admin)
        cls.kind=RequestType.objects.create(manufacturer=cls.tenant,name='Verified policy request',instructions='Attach the actual business context in your written request.',dates_required=True)
    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.worker);self.root='/api/Requests/people-test/'
    def body(self,**changes):return {'request_type':self.kind.pk,'subject':'Detailed factory request','details':'Verified synthetic operational request for approval testing.',
        'start_date':'2026-11-01','end_date':'2026-11-02','reason':'Prepared the request using the actual policy.',**changes}
    def create(self,**changes):
        r=self.api.post(self.root+'requests/',self.body(**changes),format='json');self.assertEqual(r.status_code,201,r.data);return r.data
    def action(self,obj,action,expected=200):
        r=self.api.post(self.root+f'requests/{obj["id"]}/actions/',{'action':action,'version':obj['version'],'reason':'Verified request action with detailed decision reason.'},format='json')
        self.assertEqual(r.status_code,expected,r.data);return r.data
    def test_any_one_captured_manager_can_approve_once(self):
        obj=self.action(self.create(),'submit');self.assertEqual(Approver.objects.count(),2)
        self.api.force_authenticate(self.second);approved=self.action(obj,'approve');self.assertEqual(approved['status'],'approved')
        self.api.force_authenticate(self.manager);self.action(obj,'reject',409)
        self.assertEqual(Event.objects.filter(action='approve').count(),1)
        self.assertEqual(Request.objects.get(pk=obj['id']).status,'approved')
    def test_no_self_approval_or_admin_platform_bypass(self):
        obj=self.action(self.create(),'submit');self.action(obj,'approve',403)
        self.api.force_authenticate(self.admin);self.action(obj,'approve',403)
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get(self.root+'requests/').status_code,404)
    def test_rejection_reopen_revision_and_immutable_history(self):
        obj=self.action(self.create(),'submit');self.api.force_authenticate(self.manager);obj=self.action(obj,'reject')
        self.api.force_authenticate(self.worker);obj=self.action(obj,'reopen');self.assertEqual(obj['revision'],2)
        patch=self.api.patch(self.root+f'requests/{obj["id"]}/',self.body(version=obj['version'],subject='Corrected detailed request'),format='json')
        self.assertEqual(patch.status_code,200,patch.data);obj=self.action(patch.data,'submit')
        self.assertEqual(Approver.objects.count(),4);self.assertEqual(Event.objects.filter(action='reject',revision=1).count(),1)
        self.assertEqual(obj['type_snapshot']['name'],self.kind.name)
    def test_withdraw_and_reopen_does_not_restore_decisions(self):
        obj=self.action(self.create(),'submit');obj=self.action(obj,'withdraw');self.assertIsNotNone(obj['decided_at'])
        obj=self.action(obj,'reopen');self.assertIsNone(obj['decided_at']);self.assertEqual(obj['type_snapshot'],{})
        self.api.force_authenticate(self.manager);self.assertEqual(self.api.get(self.root+f'requests/{obj["id"]}/').status_code,404)
    def test_current_assignment_and_submission_snapshot_both_required(self):
        obj=self.action(self.create(),'submit')
        ReportingLine.objects.filter(manager=self.manager_member,active=True).update(active=False,ended_at=timezone.now())
        self.api.force_authenticate(self.manager);self.action(obj,'approve',403)
        third=get_user_model().objects.create_user(username='late-manager')
        member=Membership.objects.create(manufacturer=self.tenant,user=third,role='employee')
        ReportingLine.objects.create(manufacturer=self.tenant,employee=self.worker_profile,manager=member,assigned_by=self.admin)
        self.api.force_authenticate(third);self.assertEqual(self.api.get(self.root+f'requests/{obj["id"]}/').status_code,404)
    def test_no_manager_submission_and_required_dates_fail_atomically(self):
        obj=self.create(start_date=None,end_date=None);self.action(obj,'submit',400);self.assertEqual(Approver.objects.count(),0)
        self.kind.dates_required=False;self.kind.version+=1;self.kind.save()
        ReportingLine.objects.filter(employee=self.worker_profile,active=True).update(active=False,ended_at=timezone.now())
        self.action(obj,'submit',400);self.assertEqual(Approver.objects.count(),0)
    def test_type_configuration_admin_only_unique_and_versioned(self):
        body={'name':'Actual configured request','instructions':'Enter the verified manufacturer policy here.','dates_required':False,'active':True,'reason':'Configured with the verified manufacturer requirements.'}
        self.assertEqual(self.api.post(self.root+'types/',body,format='json').status_code,403)
        self.api.force_authenticate(self.admin);r=self.api.post(self.root+'types/',body,format='json');self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(self.api.post(self.root+'types/',body,format='json').status_code,409)
        self.assertEqual(self.api.patch(self.root+f'types/{r.data["id"]}/',{**body,'version':99},format='json').status_code,409)
    def test_details_dates_strict_input_and_frozen_submitted(self):
        for changes in [{'details':'short'},{'start_date':None},{'end_date':'2026-10-01'},{'employee':self.admin_member.pk}]:
            self.assertEqual(self.api.post(self.root+'requests/',self.body(**changes),format='json').status_code,400)
        obj=self.action(self.create(),'submit')
        self.assertEqual(self.api.patch(self.root+f'requests/{obj["id"]}/',self.body(version=obj['version']),format='json').status_code,400)
    def test_drafts_private_and_register_history_paginated(self):
        obj=self.create();self.api.force_authenticate(self.manager)
        self.assertEqual(self.api.get(self.root+'requests/').data['count'],0)
        self.api.force_authenticate(self.worker)
        for n in range(11):
            r=self.api.patch(self.root+f'requests/{obj["id"]}/',self.body(version=obj['version'],subject=f'Request subject revision {n}'),format='json');self.assertEqual(r.status_code,200,r.data);obj=r.data
        history=self.api.get(self.root+f'requests/{obj["id"]}/history/').data;self.assertEqual(history['count'],12);self.assertEqual(len(history['results']),10)
        obj=self.action(obj,'submit');self.api.force_authenticate(self.manager)
        visible=self.api.get(self.root+f'requests/{obj["id"]}/history/').data
        self.assertEqual(visible['count'],1);self.assertEqual(visible['results'][0]['action'],'submit')
    def test_cross_tenant_type_and_request_are_inaccessible(self):
        foreign=RequestType.objects.create(manufacturer=self.other,name='Other policy',instructions='Private unrelated policy instructions.')
        self.assertEqual(self.api.post(self.root+'requests/',self.body(request_type=foreign.pk),format='json').status_code,404)
        obj=self.create();self.assertEqual(self.api.get('/api/Requests/people-other/requests/'+str(obj['id'])+'/').status_code,404)
    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_runtime_rls_denies_unscoped_cross_tenant_mutation_and_history_edits(self):
        obj=self.action(self.create(),'submit');role='requests_test_'+uuid.uuid4().hex[:12]
        with connection.cursor() as c:
            c.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS');c.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            c.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {role}');c.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}');c.execute(f'SET LOCAL ROLE {role}')
        try:
            set_context();self.assertEqual(Request.objects.count(),0)
            with tenant_scope(self.worker.pk,self.other.pk):self.assertEqual(Request.objects.count(),0)
            with tenant_scope(self.worker.pk,self.tenant.pk):
                self.assertEqual(Request.objects.count(),1)
                with self.assertRaises(DatabaseError),transaction.atomic():Request.objects.filter(pk=obj['id']).update(status='approved',version=obj['version']+1)
                self.assertEqual(Event.objects.all().update(reason='Tampered'),0)
                self.assertEqual(Approver.objects.all().delete()[0],0)
            with tenant_scope(self.manager.pk,self.tenant.pk):
                with self.assertRaises(DatabaseError),transaction.atomic():Request.objects.filter(pk=obj['id']).update(subject='Tampered',version=obj['version']+1)
            # Exercise INSERT ... RETURNING as the restricted employee, not only
            # reads of rows seeded by the maintenance owner.
            created=self.create(subject='Restricted employee draft visibility')
            self.action(created,'submit')
        finally:
            with connection.cursor() as c:c.execute('RESET ROLE')


@skipUnless(connection.vendor=='postgresql','PostgreSQL concurrent row locking required')
class ConcurrentRequestTests(TransactionTestCase):
    def test_two_manager_decisions_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections,close_old_connections
        RequestTests.setUpTestData()
        api=APIClient();api.force_authenticate(RequestTests.worker)
        root='/api/Requests/people-test/requests/'
        body={'request_type':RequestTests.kind.pk,'subject':'Concurrent manager review','details':'Two assigned managers will attempt a decision on the same submitted revision.',
            'start_date':'2026-11-01','end_date':'2026-11-02','reason':'Prepared a concurrency verification request.'}
        result=api.post(root,body,format='json');self.assertEqual(result.status_code,201,result.data)
        url=root+str(result.data['id'])+'/actions/'
        submitted=api.post(url,{'version':0,'action':'submit','reason':'Submitted to both assigned managers for verification.'},format='json')
        self.assertEqual(submitted.status_code,200,submitted.data)
        version=submitted.data['version']
        def decide(user_id,action):
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(get_user_model().objects.get(pk=user_id))
                return client.post(url,{'version':version,'action':action,'reason':'Concurrent manager decision must commit at most once.'},format='json').status_code
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(decide,RequestTests.manager.pk,'approve'),pool.submit(decide,RequestTests.second.pk,'reject')]
            self.assertEqual(sorted(job.result(timeout=30) for job in jobs),[200,409])
        self.assertEqual(Event.objects.filter(action__in=['approve','reject']).count(),1)
