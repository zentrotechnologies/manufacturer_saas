import uuid
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from core.models import Membership
from core.tenancy import tenant_scope
from . import test_journals as fixtures
from .models import ReviewPolicy,ReviewPolicyEvent,JournalReview,JournalReviewEvent,Journal


class JournalReviewTests(TestCase):
    setUpTestData=classmethod(fixtures.JournalDraftTests.setUpTestData.__func__)
    configuration=fixtures.JournalDraftTests.configuration
    values=fixtures.JournalDraftTests.values
    create=fixtures.JournalDraftTests.create

    def setUp(self):
        fixtures.JournalDraftTests.setUp(self)
        self.reviewers=[]
        for number in range(2):
            user=get_user_model().objects.create_user(username=f'journal-reviewer-{number}')
            member=Membership.objects.create(user=user,manufacturer=self.tenant,role='admin')
            self.reviewers.append(member)

    def policy(self,**changes):
        values={'active':True,'mode':'any','allow_contributors':False,'reviewer_memberships':[row.pk for row in self.reviewers],
                'reason':'Explicit synthetic review policy setup, no real company assignments'}
        values.update(changes)
        result=self.api.post(self.config+f"review-policies/{self.book['id']}/",values,format='json')
        self.assertEqual(result.status_code,200,result.data);return result.data

    def submit(self,draft,**changes):
        values={'journal_version':draft['version'],'client_request_id':str(uuid.uuid4()),'reason':'Submit saved synthetic revision for independent review'}
        values.update(changes)
        result=self.api.post(self.base+str(draft['id'])+'/review/',values,format='json')
        self.assertEqual(result.status_code,201,result.data);return result.data,values

    def decide(self,review,member=None,action='approve',**changes):
        self.api.force_authenticate((member or self.reviewers[0]).user)
        values={'version':review['version'],'action':action,'reason':'Independent synthetic review decision with retained evidence',
                'client_request_id':str(uuid.uuid4())}
        values.update(changes)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",values,format='json')
        self.assertEqual(result.status_code,200,result.data);return result.data,values

    def test_any_one_approval_freezes_source_and_is_not_a_financial_posting(self):
        self.policy();draft=self.create();review,request=self.submit(draft)
        self.assertEqual(review['status'],'pending')
        self.assertEqual(review['source_snapshot']['journal']['debit_total'],'0.30')
        changed=self.api.patch(self.base+str(draft['id'])+'/',self.values(version=0),format='json')
        self.assertEqual(changed.status_code,400)
        approved,_=self.decide(review)
        self.assertEqual(approved['status'],'approved')
        self.assertEqual(Journal.objects.get(pk=draft['id']).status,'draft')
        self.assertEqual(JournalReviewEvent.objects.filter(review_id=review['id']).count(),2)
        withdrawn,_=self.decide(approved,action='withdraw')
        self.assertEqual(withdrawn['status'],'withdrawn')
        self.api.force_authenticate(self.admin)
        changed=self.api.patch(self.base+str(draft['id'])+'/',self.values(version=0),format='json')
        self.assertEqual(changed.status_code,200,changed.data)

    def test_all_reviewers_reject_decision_history_and_exact_retry(self):
        self.policy(mode='all');draft=self.create();review,request=self.submit(draft)
        repeated=self.api.post(self.base+str(draft['id'])+'/review/',request,format='json')
        self.assertEqual(repeated.status_code,200);self.assertTrue(repeated.data['replayed'])
        first,values=self.decide(review)
        self.assertEqual(first['status'],'pending')
        repeated=self.api.post(self.config+f"reviews/{review['id']}/actions/",values,format='json')
        self.assertEqual(repeated.status_code,200);self.assertTrue(repeated.data['replayed'])
        rejected,_=self.decide(first,member=self.reviewers[1],action='reject')
        self.assertEqual(rejected['status'],'rejected')
        self.assertEqual(len(rejected['votes']),2)

    def test_contributors_require_explicit_policy_permission(self):
        own=Membership.objects.get(user=self.admin,manufacturer=self.tenant)
        self.policy(reviewer_memberships=[own.pk]);draft=self.create()
        result=self.api.post(self.base+str(draft['id'])+'/review/',{'journal_version':0,'client_request_id':str(uuid.uuid4()),
            'reason':'Attempt independent review without another reviewer'},format='json')
        self.assertEqual(result.status_code,400)
        self.policy(version=0,allow_contributors=True,reviewer_memberships=[own.pk])
        review,_=self.submit(draft)
        approved,_=self.decide(review,member=own)
        self.assertEqual(approved['status'],'approved')

    def test_employee_and_foreign_policy_reviewers_do_not_receive_access(self):
        employee=Membership.objects.get(user=self.employee,manufacturer=self.tenant)
        values={'active':True,'mode':'any','allow_contributors':False,'reviewer_memberships':[employee.pk],'reason':'Reject unconfirmed employee accounting permission'}
        result=self.api.post(self.config+f"review-policies/{self.book['id']}/",values,format='json')
        self.assertEqual(result.status_code,400)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.config+'reviews/').status_code,403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(self.config+'reviews/').status_code,404)

    def test_all_mode_needs_every_vote_and_duplicate_or_unassigned_votes_fail(self):
        self.policy(mode='all');draft=self.create();review,_=self.submit(draft)
        first,_=self.decide(review)
        self.assertEqual(first['status'],'pending')
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{'version':first['version'],'action':'approve',
            'reason':'Do not count one reviewer more than once','client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,400)
        own=Membership.objects.get(user=self.admin,manufacturer=self.tenant)
        self.api.force_authenticate(own.user)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{'version':first['version'],'action':'approve',
            'reason':'Do not allow an unassigned author vote','client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,400)
        approved,_=self.decide(first,member=self.reviewers[1])
        self.assertEqual(approved['status'],'approved')

    def test_policy_changes_block_decisions_but_allow_withdrawal_and_new_policy_review(self):
        self.policy();draft=self.create();review,_=self.submit(draft)
        self.policy(version=0,mode='all')
        self.api.force_authenticate(self.reviewers[0].user)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{'version':0,'action':'approve',
            'reason':'Old policy approval must not silently proceed','client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,400)
        self.assertTrue(self.api.get(self.config+f"reviews/{review['id']}/").data['policy_changed'])
        self.decide(review,action='withdraw')
        self.api.force_authenticate(self.admin)
        replacement,_=self.submit(draft)
        self.assertNotEqual(replacement['policy_event_id'],review['policy_event_id'])
        self.assertEqual(ReviewPolicyEvent.objects.count(),2)

    def test_actor_bound_retry_and_stale_review_do_not_create_votes(self):
        self.policy();draft=self.create();review,_=self.submit(draft)
        approved,values=self.decide(review)
        self.api.force_authenticate(self.reviewers[1].user)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",values,format='json')
        self.assertEqual(result.status_code,409)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{**values,'client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,409)
        self.assertEqual(JournalReview.objects.get(pk=review['id']).votes,approved['votes'])

    def test_database_guards_require_exact_audit_and_block_direct_frozen_edits(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards required')
        self.policy();draft=self.create();review,_=self.submit(draft)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                ReviewPolicy.objects.filter(book_id=self.book['id']).update(version=1,mode='all')
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            with self.assertRaises(DatabaseError),transaction.atomic():
                Journal.objects.filter(pk=draft['id']).update(version=1,narration='Bypass attempt against a frozen saved journal')
            with self.assertRaises(DatabaseError),transaction.atomic():
                JournalReviewEvent.objects.filter(review_id=review['id']).update(reason='Tamper with immutable approval history')

    def test_policy_revision_labels_are_frozen_and_stale_updates_fail(self):
        policy=self.policy()
        self.reviewers[0].user.username='renamed-reviewer'
        self.reviewers[0].user.save(update_fields=['username'])
        current=self.api.get(self.config+f"review-policies/{self.book['id']}/")
        self.assertEqual(current.data['reviewers'][0]['username'],'journal-reviewer-0')
        self.policy(version=policy['version'],mode='all')
        stale=self.api.post(self.config+f"review-policies/{self.book['id']}/",{
            **{key:policy[key] for key in ['active','mode','allow_contributors','reviewer_memberships']},
            'version':0,'reason':'Stale policy edits must not overwrite a newer rule'},format='json')
        self.assertEqual(stale.status_code,409)
        history=self.api.get(self.config+f"review-policies/{self.book['id']}/history/").data
        self.assertEqual(history['count'],2)
        self.assertEqual(history['results'][0]['snapshot']['reviewers'][0]['username'],'renamed-reviewer')
        self.assertEqual(history['results'][1]['snapshot']['reviewers'][0]['username'],'journal-reviewer-0')

    def test_foreign_and_duplicate_reviewers_are_rejected_without_policy(self):
        foreign=Membership.objects.get(user=self.other,manufacturer=self.foreign)
        values={'active':True,'mode':'any','allow_contributors':False,
            'reviewer_memberships':[foreign.pk],'reason':'Foreign review assignments must be rejected'}
        url=self.config+f"review-policies/{self.book['id']}/"
        self.assertEqual(self.api.post(url,values,format='json').status_code,400)
        values['reviewer_memberships']=[self.reviewers[0].pk]*2
        self.assertEqual(self.api.post(url,values,format='json').status_code,400)
        self.assertEqual(ReviewPolicy.objects.count(),0)

    def test_frozen_evidence_cannot_be_withdrawn_or_added_and_retry_still_works(self):
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        from .test_evidence import EvidenceTests
        with tempfile.TemporaryDirectory(prefix='review_evidence_') as folder,override_settings(MEDIA_ROOT=folder):
            draft=self.create();url=self.base+str(draft['id'])+'/evidence/'
            def values():return EvidenceTests.upload_values(self)
            # The reusable helper needs only this image factory.
            self.image=lambda:EvidenceTests.image(self)
            payload=values();identifier=payload['client_request_id']
            uploaded=self.api.post(url,payload,format='multipart')
            self.assertEqual(uploaded.status_code,201,uploaded.data)
            self.policy();review,_=self.submit(draft)
            self.assertEqual(len(review['source_snapshot']['evidence']),1)
            count=len(list(Path(folder).rglob('*.png')))
            repeat=values();repeat['client_request_id']=identifier
            self.assertEqual(self.api.post(url,repeat,format='multipart').status_code,200)
            self.assertEqual(self.api.post(url,values(),format='multipart').status_code,400)
            result=self.api.post(url+str(uploaded.data['document']['id'])+'/withdraw/',{
                'journal_version':0,'reason':'Frozen evidence cannot be withdrawn during review',
                'client_request_id':str(uuid.uuid4())},format='json')
            self.assertEqual(result.status_code,400)
            self.assertEqual(len(list(Path(folder).rglob('*.png'))),count)
            self.assertIsNotNone(self.api.get(self.base+str(draft['id'])+'/').data['review_lock'])
            self.decide(review,action='withdraw');self.api.force_authenticate(self.admin)
            self.assertIsNone(self.api.get(self.base+str(draft['id'])+'/').data['review_lock'])

    def test_deactivated_reviewer_cannot_vote_and_admin_can_withdraw(self):
        self.policy();review,_=self.submit(self.create())
        self.reviewers[0].active=False;self.reviewers[0].save(update_fields=['active'])
        self.api.force_authenticate(self.reviewers[0].user)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{
            'version':0,'action':'approve','reason':'Inactive reviewer must never decide the request',
            'client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,404)
        own=Membership.objects.get(user=self.admin,manufacturer=self.tenant)
        withdrawn,_=self.decide(review,member=own,action='withdraw')
        self.assertEqual(withdrawn['status'],'withdrawn')

    def test_closed_year_blocks_new_requests_and_decisions_but_preserves_withdrawal(self):
        self.policy();draft=self.create();review,_=self.submit(draft)
        payload=fixtures.configuration_tests.AccountingConfigurationTests.payload(self,'years',self.book['id'],
            version=0,closed=True,reason='Close synthetic financial year without creating closing postings')
        closed=self.api.patch(self.config+f"years/{self.year['id']}/",payload,format='json')
        self.assertEqual(closed.status_code,200,closed.data)
        self.api.force_authenticate(self.reviewers[0].user)
        result=self.api.post(self.config+f"reviews/{review['id']}/actions/",{
            'version':0,'action':'approve','reason':'Do not approve an entry after closing its financial year',
            'client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,400)
        self.decide(review,action='withdraw');self.api.force_authenticate(self.admin)
        result=self.api.post(self.base+str(draft['id'])+'/review/',{
            'journal_version':0,'reason':'Do not start a fresh review in a closed financial year',
            'client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,400)

    def test_restricted_role_can_review_but_employee_foreign_and_empty_context_see_nothing(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS required')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            self.policy();draft=self.create();review,_=self.submit(draft);self.decide(review)
            for actor,tenant in [('', ''),(self.employee.pk,self.tenant.pk),(self.other.pk,self.foreign.pk)]:
                with tenant_scope(actor,tenant):
                    for model in [ReviewPolicy,ReviewPolicyEvent,JournalReview,JournalReviewEvent]:
                        self.assertEqual(model.objects.count(),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE');cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
