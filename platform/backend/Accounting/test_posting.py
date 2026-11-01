import uuid
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from core.models import Membership
from core.tenancy import tenant_scope
from . import test_ledger_facts as fixtures,posting
from .models import LedgerEntry,LedgerLine,PostingPolicy,PostingPolicyEvent,JournalReview


class ManualPostingTests(TestCase):
    setUpTestData=classmethod(fixtures.LedgerFactTests.setUpTestData.__func__)
    configuration=fixtures.LedgerFactTests.configuration
    values=fixtures.LedgerFactTests.values
    create=fixtures.LedgerFactTests.create
    policy=fixtures.LedgerFactTests.policy
    submit=fixtures.LedgerFactTests.submit
    decide=fixtures.LedgerFactTests.decide
    entry=fixtures.LedgerFactTests.entry
    lines=fixtures.LedgerFactTests.lines
    complete=fixtures.LedgerFactTests.complete

    def setUp(self):
        fixtures.LedgerFactTests.setUp(self)
        self.root=self.config+'ledger/';self.post_url=self.root+f"posting-reviews/{self.approved['id']}/post/"
        self.owner=Membership.objects.get(user=self.admin,manufacturer=self.tenant)

    def permission(self,**changes):
        policy=PostingPolicy.objects.get(book_id=self.book['id'])
        values={key:getattr(policy,key) for key in posting.POLICY_FIELDS if key not in ['id','book_id']}
        values['reason']='Explicit synthetic revision of manual financial authority';values.update(changes)
        response=self.api.post(self.root+f"posting-policies/{self.book['id']}/",values,format='json')
        self.assertEqual(response.status_code,200,response.data);return response.data

    def post_values(self,**changes):
        values={'review_version':self.approved['version'],'policy_version':0,'client_request_id':str(uuid.uuid4()),
            'reason':'Post explicitly reviewed synthetic journal into retained immutable ledger'}
        values.update(changes);return values

    def post(self,values=None,expected=200):
        result=self.api.post(self.post_url,values or self.post_values(),format='json')
        self.assertEqual(result.status_code,expected,result.data);return result.data

    def reversal_values(self,**changes):
        values={'financial_year_id':self.year['id'],'entry_date':'2026-06-01','reference':'REV-MANUAL',
            'narration':'Retained manual reversal of synthetic approved journal','policy_version':0,
            'reason':'Record exact synthetic reversal while preserving the original evidence','client_request_id':str(uuid.uuid4())}
        values.update(changes);return values

    def test_post_exact_retry_and_changed_action_are_single_immutable_facts(self):
        values=self.post_values();first=self.post(values)
        self.assertFalse(first['replayed'])
        repeat=self.post(values);self.assertTrue(repeat['replayed']);self.assertEqual(repeat['entry']['id'],first['entry']['id'])
        self.post({**values,'reason':'Different reason with a reused ledger action identifier'},409)
        self.post(self.post_values(),409)
        self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(1,3))
        self.assertEqual(LedgerEntry.objects.get().posting_policy_event.version,0)
        self.assertEqual(self.api.get(self.root+f"posting-reviews/?book={self.book['id']}").data['count'],0)
        preview=self.api.get(self.root+f"posting-reviews/{self.approved['id']}/").data
        self.assertFalse(preview['can_post']);self.assertEqual(preview['existing_entry_id'],first['entry']['id'])

    def test_missing_disabled_stale_and_forged_posting_inputs_create_nothing(self):
        self.post(self.post_values(policy_version=99),409)
        self.post(self.post_values(review_version=0),409)
        self.post({**self.post_values(),'debit_total':'0.01'},400)
        self.permission(active=False)
        self.post(self.post_values(policy_version=1),400)
        self.assertEqual(LedgerEntry.objects.count(),0)
        self.assertFalse(self.api.get(self.root+f"posting-reviews/{self.approved['id']}/").data['can_post'])

    def test_explicit_contributor_and_review_voter_separation_are_independent(self):
        self.permission(allow_contributors=False,allow_reviewers=False)
        self.post(self.post_values(policy_version=1),400)
        self.permission(version=1,posting_memberships=[self.reviewers[0].pk],reversal_memberships=[self.reviewers[1].pk])
        self.api.force_authenticate(self.reviewers[0].user)
        self.post(self.post_values(policy_version=2),400)
        self.api.force_authenticate(self.admin)
        self.permission(version=2,posting_memberships=[self.reviewers[1].pk])
        self.api.force_authenticate(self.reviewers[1].user)
        self.assertTrue(self.api.get(self.root+f"posting-reviews/{self.approved['id']}/").data['can_post'])
        result=self.post(self.post_values(policy_version=3))
        self.assertEqual(result['entry']['actor_id'],self.reviewers[1].user_id)

    def test_role_and_cross_tenant_assignments_cannot_enable_authority(self):
        current=self.api.get(self.root+f"posting-policies/{self.book['id']}/").data
        values={key:current[key] for key in posting.POLICY_FIELDS if key not in ['id','book_id']}
        values['reason']='Reject foreign or inactive synthetic authority assignments'
        foreign=Membership.objects.get(user=self.other,manufacturer=self.foreign)
        employee=Membership.objects.get(user=self.employee,manufacturer=self.tenant)
        for selected in [[foreign.pk],[employee.pk],[self.owner.pk,self.owner.pk],[]]:
            result=self.api.post(self.root+f"posting-policies/{self.book['id']}/",{**values,'posting_memberships':selected},format='json')
            self.assertEqual(result.status_code,400)
        self.assertEqual(PostingPolicyEvent.objects.count(),1)
        self.api.force_authenticate(self.employee);self.post(expected=403)
        self.api.force_authenticate(self.other);self.post(expected=404)

    def test_reversal_exact_retry_preserves_original_and_only_one_reversal(self):
        original=self.post()['entry'];url=self.root+f"entries/{original['id']}/reverse/"
        values=self.reversal_values();result=self.api.post(url,values,format='json')
        self.assertEqual(result.status_code,200,result.data)
        reversal=result.data['entry'];self.assertEqual(reversal['reverses_id'],original['id'])
        retry=self.api.post(url,values,format='json');self.assertEqual(retry.status_code,200);self.assertTrue(retry.data['replayed'])
        self.assertEqual(self.api.post(url,self.reversal_values(),format='json').status_code,409)
        self.assertEqual(self.api.post(self.root+f"entries/{reversal['id']}/reverse/",self.reversal_values(reference='REV-TWICE'),format='json').status_code,400)
        self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(2,6))
        self.assertEqual(JournalReview.objects.get(pk=self.approved['id']).status,'approved')
        self.assertEqual(self.api.get(self.root+f"entries/{original['id']}/").data['entry']['debit_total'],'0.30')

    def test_original_poster_reversal_rule_requires_a_different_assigned_actor(self):
        original=self.post()['entry'];self.permission(allow_original_poster_reverse=False,reversal_memberships=[self.owner.pk,self.reviewers[1].pk])
        url=self.root+f"entries/{original['id']}/reverse/"
        self.assertEqual(self.api.post(url,self.reversal_values(policy_version=1),format='json').status_code,400)
        self.api.force_authenticate(self.reviewers[1].user)
        result=self.api.post(url,self.reversal_values(policy_version=1),format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.data['entry']['actor_id'],self.reviewers[1].user_id)

    def test_retry_is_actor_bound_and_stays_available_after_policy_disable(self):
        values=self.post_values();first=self.post(values)
        self.api.force_authenticate(self.reviewers[1].user);self.post(values,409)
        self.api.force_authenticate(self.admin);self.permission(active=False)
        repeat=self.post(values);self.assertTrue(repeat['replayed']);self.assertEqual(repeat['entry']['id'],first['entry']['id'])

    def test_database_rejects_direct_separation_bypass_missing_audit_and_history_tampering(self):
        self.permission(allow_contributors=False)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry()
            with self.assertRaises(DatabaseError),transaction.atomic():
                PostingPolicy.objects.filter(book_id=self.book['id']).update(version=2,allow_contributors=True)
                self.complete()
            with self.assertRaises(DatabaseError),transaction.atomic():PostingPolicyEvent.objects.update(reason='Rewrite immutable financial authority history')
        self.assertEqual(PostingPolicy.objects.get(book_id=self.book['id']).version,1)
        self.assertEqual(LedgerEntry.objects.count(),0)

    def test_actual_restricted_role_can_post_only_with_explicit_active_authority(self):
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            result=self.post();self.assertIsNotNone(result['entry']['id'])
            reverse=self.api.post(self.root+f"entries/{result['entry']['id']}/reverse/",self.reversal_values(),format='json')
            self.assertEqual(reverse.status_code,200,reverse.data)
            self.assertEqual(LedgerEntry.objects.count(),2)
            with connection.cursor() as cursor:
                cursor.execute("SELECT has_table_privilege(current_user,'\"Accounting_ledgerentry\"','UPDATE'),has_table_privilege(current_user,'\"Accounting_ledgerline\"','UPDATE')")
                self.assertEqual(cursor.fetchone(),(False,False))
            for actor,tenant in [('', ''),(self.employee.pk,self.tenant.pk),(self.other.pk,self.foreign.pk)]:
                with tenant_scope(actor,tenant):
                    for model in [PostingPolicy,PostingPolicyEvent,LedgerEntry,LedgerLine]:self.assertEqual(model.objects.count(),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):self.complete()
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
