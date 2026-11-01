"""Database ledger invariants only; runtime posting/API is deliberately unavailable."""
import copy,uuid
from datetime import date
from decimal import Decimal,localcontext
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from core.tenancy import tenant_scope
from . import test_reviews as fixtures,reviews,tests as configuration_fixtures
from .models import JournalReview,LedgerEntry,LedgerLine,Account,PostingPolicy
from . import posting
from core.models import Membership


class LedgerFactTests(TestCase):
    setUpTestData=classmethod(fixtures.JournalReviewTests.setUpTestData.__func__)
    configuration=fixtures.JournalReviewTests.configuration
    values=fixtures.JournalReviewTests.values
    create=fixtures.JournalReviewTests.create
    policy=fixtures.JournalReviewTests.policy
    submit=fixtures.JournalReviewTests.submit
    decide=fixtures.JournalReviewTests.decide

    def setUp(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL invariant and restricted-role acceptance')
        fixtures.JournalReviewTests.setUp(self)
        self.policy();self.draft=self.create();self.review,_=self.submit(self.draft)
        self.approved,_=self.decide(self.review)
        self.api.force_authenticate(self.admin)
        member=Membership.objects.get(user=self.admin,manufacturer=self.tenant)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            posting.save_policy(member,{'active':True,'posting_memberships':[member.pk],'reversal_memberships':[member.pk],
                'allow_contributors':True,'allow_reviewers':True,'allow_original_poster_reverse':True,
                'reason':'Explicit synthetic maintenance fixture authority, no real assignments'},self.book['id'])

    def entry(self,original=None,**changes):
        review=JournalReview.objects.get(pk=self.approved['id'])
        snapshot=reviews.review_snapshot(review) if original is None else copy.deepcopy(original.review_snapshot)
        source=snapshot['source_snapshot']['journal']
        values={'manufacturer':self.tenant,'book_id':self.book['id'],'financial_year_id':self.year['id'],
            'posting_policy_event':PostingPolicy.objects.get(book_id=self.book['id']).events.order_by('-version').first(),
            'source_review':review,'source_review_version':snapshot['version'],'review_snapshot':snapshot,
            'reference':source['reference'] if original is None else 'REV-'+str(original.pk),
            'narration':source['narration'] if original is None else 'Synthetic exact reversal of retained original entry',
            'entry_date':source['entry_date'] if original is None else date(2026,6,1),'reverses':original,
            'debit_total':Decimal(source['debit_total']),'credit_total':Decimal(source['credit_total']),
            'actor':self.admin,'reason':'Synthetic maintenance-only ledger invariant acceptance fixture',
            'client_request_id':uuid.uuid4(),'request_hash':'a'*64}
        values.update(changes)
        return LedgerEntry.objects.create(**values)

    def lines(self,entry,**changes):
        source=entry.review_snapshot['source_snapshot']['journal']['lines']
        if entry.reverses_id:
            source=[{'position':line.position,'account_id':line.account_id,'account_code':line.account_code,
                'account_name':line.account_name,'description':line.description,'debit':str(line.credit),'credit':str(line.debit)}
                for line in entry.reverses.lines.order_by('position')]
        for line in source:
            values={**line,'manufacturer':self.tenant,'book_id':entry.book_id,'entry':entry,
                'account_type':Account.objects.get(pk=line['account_id']).account_type}
            values.update(changes);LedgerLine.objects.create(**values)

    def complete(self):
        with connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE');cursor.execute('SET CONSTRAINTS ALL DEFERRED')

    def test_exact_approved_source_and_permanent_review_journal_freeze(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            entry=self.entry();self.lines(entry);self.complete()
            self.assertEqual(entry.lines.count(),3)
            for operation in [lambda:LedgerEntry.objects.filter(pk=entry.pk).update(reason='Attempt to change a posted fact'),
                    lambda:LedgerEntry.objects.filter(pk=entry.pk).delete(),
                    lambda:LedgerLine.objects.filter(entry=entry).update(debit='1'),
                    lambda:LedgerLine.objects.filter(entry=entry).delete()]:
                with self.assertRaises(DatabaseError),transaction.atomic():operation()
        withdrawn=self.api.post(self.config+f"reviews/{self.review['id']}/actions/",{
            'version':1,'action':'withdraw','reason':'Cannot withdraw a source after it is retained in the ledger',
            'client_request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(withdrawn.status_code,400)
        self.assertEqual(JournalReview.objects.get(pk=self.review['id']).status,'approved')
        changed=self.api.patch(self.base+str(self.draft['id'])+'/',self.values(version=0),format='json')
        self.assertEqual(changed.status_code,400)

    def test_missing_lines_or_changed_amounts_snapshot_labels_and_totals_are_rejected(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry();self.complete()
            for changes in [{'debit_total':Decimal('0.31'),'credit_total':Decimal('0.31')},
                    {'source_review_version':0},{'reference':'Wrong source identity'},
                    {'entry_date':date(2026,5,2)},{'review_snapshot':{}},{'currency':'USD'}]:
                with self.assertRaises(DatabaseError),transaction.atomic():self.entry(**changes)
            for changes in [{'debit':'0.50'},{'account_name':'Tampered approved account name'},
                    {'description':'Changed approved description'},{'account_type':'expense'},{'position':500}]:
                with self.assertRaises(DatabaseError),transaction.atomic():
                    entry=self.entry();self.lines(entry,**changes);self.complete()
            self.assertEqual(LedgerEntry.objects.count(),0)

    def test_reversal_swaps_every_original_line_without_rewriting_the_source(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            original=self.entry();self.lines(original);self.complete()
            retained=list(original.lines.order_by('position').values())
            reversal=self.entry(original);self.lines(reversal);self.complete()
            self.assertEqual(reversal.reverses_id,original.pk)
            for before,after in zip(original.lines.order_by('position'),reversal.lines.order_by('position')):
                self.assertEqual((before.account_id,before.debit,before.credit),(after.account_id,after.credit,after.debit))
            with localcontext() as context:
                context.prec=40
                self.assertEqual(sum((line.debit-line.credit for line in LedgerLine.objects.all()),Decimal(0)),0)
            self.assertEqual(retained,list(original.lines.order_by('position').values()))
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry(original,reference='REV-TWICE')
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry(reversal,reference='REVERSE-REVERSAL')
            self.assertEqual(LedgerEntry.objects.count(),2)

    def test_wrong_actor_and_changed_policy_cannot_post_an_old_approval(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                self.entry(actor=self.reviewers[0].user)
        self.policy(version=0,mode='all')
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry()
        self.policy(version=1,mode='any')
        # The original approval remains tied to policy revision zero, never silently rebound.
        self.assertEqual(JournalReview.objects.get(pk=self.approved['id']).policy_event.version,0)
        self.assertEqual(LedgerEntry.objects.count(),0)

    def test_pending_review_inactive_account_and_closed_year_cannot_create_facts(self):
        pending,_=self.submit(self.create(self.values(reference='PENDING-LEDGER-SOURCE')))
        approved=self.approved;self.approved=pending
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry()
        self.approved=approved
        payload=configuration_fixtures.AccountingConfigurationTests.payload(self,'accounts',self.book['id'],
            code='DEBIT',version=0,active=False)
        changed=self.api.patch(self.config+f"accounts/{self.debit['id']}/",payload,format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                entry=self.entry();self.lines(entry);self.complete()
        changed=self.api.patch(self.config+f"accounts/{self.debit['id']}/",{**payload,'active':True,'version':1},format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        payload=configuration_fixtures.AccountingConfigurationTests.payload(self,'years',self.book['id'],version=0,closed=True)
        closed=self.api.patch(self.config+f"years/{self.year['id']}/",payload,format='json')
        self.assertEqual(closed.status_code,200,closed.data)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry()
            self.assertEqual(LedgerEntry.objects.count(),0)

    def test_later_open_year_reversal_preserves_original_closed_year(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            original=self.entry();self.lines(original);self.complete()
        payload=configuration_fixtures.AccountingConfigurationTests.payload(self,'years',self.book['id'],version=0,closed=True)
        closed=self.api.patch(self.config+f"years/{self.year['id']}/",payload,format='json')
        self.assertEqual(closed.status_code,200,closed.data)
        later=self.configuration('years',self.book['id'],starts_on='2027-04-01',ends_on='2028-03-31')
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():self.entry(original)
            reversal=self.entry(original,financial_year_id=later['id'],entry_date=date(2027,4,1))
            self.lines(reversal);self.complete()
            self.assertEqual((original.financial_year_id,reversal.financial_year_id),(self.year['id'],later['id']))

    def test_reversal_date_and_source_cannot_be_forged(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            original=self.entry();self.lines(original);self.complete()
            for changes in [{'entry_date':date(2026,4,1)},{'source_review_version':0},
                    {'review_snapshot':{}},{'entry_date':date(2027,5,1)}]:
                with self.assertRaises(DatabaseError),transaction.atomic():self.entry(original,**changes)
            with self.assertRaises(DatabaseError),transaction.atomic():
                reversal=self.entry(original);self.lines(reversal,debit='0.01')
            self.assertEqual(LedgerEntry.objects.count(),1)

    def test_runtime_role_has_tenant_admin_read_but_unassigned_actors_cannot_write(self):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            entry=self.entry();self.lines(entry);self.complete()
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            with tenant_scope(self.reviewers[0].user_id,self.tenant.pk):
                self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(1,3))
                with self.assertRaises(DatabaseError),transaction.atomic():self.entry(actor=self.reviewers[0].user)
                with self.assertRaises(DatabaseError),transaction.atomic():self.lines(entry)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT has_table_privilege(current_user,'\"Accounting_ledgerentry\"','INSERT'),has_table_privilege(current_user,'\"Accounting_ledgerline\"','INSERT')")
                    self.assertEqual(cursor.fetchone(),(True,True))
            for actor,tenant in [('', ''),(self.employee.pk,self.tenant.pk),(self.other.pk,self.foreign.pk)]:
                with tenant_scope(actor,tenant):self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(0,0))
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
