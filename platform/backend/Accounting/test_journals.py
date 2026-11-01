import uuid
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,TransactionTestCase
from rest_framework.test import APIClient
from core.tenancy import tenant_scope
from . import tests as configuration_tests
from .models import Journal,JournalLine,JournalEvent,Account
from . import journals


class JournalDraftTests(TestCase):
    setUpTestData=classmethod(configuration_tests.AccountingConfigurationTests.setUpTestData.__func__)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.config='/api/Accounting/accounting-test/';self.base=self.config+'journals/'
        self.book=self.configuration('books')
        self.year=self.configuration('years',self.book['id'])
        self.debit=self.configuration('accounts',self.book['id'],code='DEBIT')
        self.credit=self.configuration('accounts',self.book['id'],code='CREDIT',account_type='liability')

    def configuration(self,kind,book=None,**changes):
        values=configuration_tests.AccountingConfigurationTests.payload(self,kind,book,**changes)
        result=self.api.post(self.config+kind+'/',values,format='json');self.assertEqual(result.status_code,201,result.data);return result.data

    def values(self,**changes):
        values={'book_id':self.book['id'],'financial_year_id':self.year['id'],'reference':'JRN-QA-001','entry_date':'2026-05-01',
            'narration':'Synthetic manual journal draft for exact balance testing','reason':'Validate isolated draft and retained journal history',
            'client_request_id':str(uuid.uuid4()),'lines':[{'account':self.debit['id'],'debit':'0.10','description':'First split debit'},
            {'account':self.debit['id'],'debit':'0.20','description':'Second split debit'},{'account':self.credit['id'],'credit':'0.30','description':'Balanced credit'}]}
        values.update(changes);return values

    def create(self,values=None):
        result=self.api.post(self.base,values or self.values(),format='json');self.assertEqual(result.status_code,201,result.data);return result.data

    def test_create_edit_exact_history_and_retained_revision_lines(self):
        draft=self.create();self.assertEqual((draft['debit_total'],draft['credit_total'],draft['status']),('0.30','0.30','draft'))
        result=self.api.patch(self.base+str(draft['id'])+'/',self.values(version=0,narration='Revised explanation with original retained lines'),format='json')
        self.assertEqual(result.status_code,200,result.data);self.assertEqual(result.data['version'],1)
        history=self.api.get(self.base+str(draft['id'])+'/history/').data
        self.assertEqual(history['count'],2)
        self.assertEqual(history['results'][1]['snapshot']['narration'],draft['narration'])
        self.assertEqual(JournalLine.objects.count(),6)
        stale=self.api.patch(self.base+str(draft['id'])+'/',self.values(version=0),format='json');self.assertEqual(stale.status_code,409)
        self.assertEqual(JournalEvent.objects.count(),2)

    def test_exact_retry_is_idempotent_but_changed_payload_conflicts(self):
        values=self.values();draft=self.create(values)
        retry=self.api.post(self.base,values,format='json');self.assertEqual(retry.status_code,200,retry.data);self.assertTrue(retry.data['replayed'])
        self.assertEqual(retry.data['id'],draft['id']);self.assertEqual(Journal.objects.count(),1)
        self.assertEqual(self.api.post(self.base,{**values,'narration':'Changed details with a reused save identifier'},format='json').status_code,409)
        edit=self.values(version=0);url=self.base+str(draft['id'])+'/'
        self.assertEqual(self.api.patch(url,edit,format='json').status_code,200)
        retry=self.api.patch(url,edit,format='json');self.assertEqual(retry.status_code,200);self.assertTrue(retry.data['replayed'])
        old=self.api.post(self.base,values,format='json');self.assertEqual(old.data['version'],0);self.assertEqual(old.data['latest_version'],1)
        self.assertEqual(JournalEvent.objects.count(),2)

    def test_invalid_balancing_dates_fields_or_accounts_leave_no_journal(self):
        cases=[{'entry_date':'2027-04-01'},{'entry_date':'20260501'},{'status':'posted'},{'active':True},
            {'lines':[{'account':self.debit['id'],'debit':'1.001'},{'account':self.credit['id'],'credit':'1'}]},
            {'lines':[{'account':self.debit['id'],'debit':'1'},{'account':self.credit['id'],'credit':'.99'}]},
            {'lines':[{'account':True,'debit':'1'},{'account':self.credit['id'],'credit':'1'}]},
            {'lines':[{'account':self.debit['id'],'debit':'NaN'},{'account':self.credit['id'],'credit':'NaN'}]}]
        for changes in cases:
            with self.subTest(changes=changes):self.assertEqual(self.api.post(self.base,self.values(**changes),format='json').status_code,400)
        self.assertEqual(Journal.objects.count(),0);self.assertEqual(JournalLine.objects.count(),0);self.assertEqual(JournalEvent.objects.count(),0)

    def test_closed_year_and_grouping_or_inactive_accounts_reject(self):
        account=self.debit
        for changes in [{'posting_allowed':False},{'active':False}]:
            updated=self.api.patch(self.config+f"accounts/{account['id']}/",configuration_tests.AccountingConfigurationTests.payload(self,'accounts',self.book['id'],code='DEBIT',version=account['version'],**changes),format='json')
            self.assertEqual(updated.status_code,200,updated.data);account=updated.data
            self.assertEqual(self.api.post(self.base,self.values(),format='json').status_code,400)
        updated=self.api.patch(self.config+f"years/{self.year['id']}/",configuration_tests.AccountingConfigurationTests.payload(self,'years',self.book['id'],closed=True,version=0),format='json')
        self.assertEqual(updated.status_code,200,updated.data)
        self.assertEqual(self.api.get(self.config+'years/?closed=0').data['count'],0)
        self.assertEqual(self.api.get(self.config+'years/?closed=invalid').status_code,400)
        self.assertEqual(self.api.get(self.config+'accounts/?posting_allowed=1&active=1').data['count'],1)
        self.assertEqual(self.api.post(self.base,self.values(),format='json').status_code,400)

    def test_admin_only_tenant_scope_and_method_restrictions(self):
        draft=self.create();url=self.base+str(draft['id'])+'/'
        for user,status in [(self.employee,403),(self.other,404),(self.platform,404)]:
            self.api.force_authenticate(user)
            for target in [self.base,url,url+'history/']:self.assertEqual(self.api.get(target).status_code,status)
            self.assertEqual(self.api.post(self.base,self.values(reference='JRN-OTHER'),format='json').status_code,status)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.delete(url).status_code,405)
        self.assertEqual(self.api.post(url,{},format='json').status_code,405)
        self.assertEqual(self.api.patch(self.base,{},format='json').status_code,405)
        self.assertEqual(self.api.post(url+'post/',{},format='json').status_code,404)

    def test_register_date_filters_and_history_pagination(self):
        draft=self.create();url=self.base+str(draft['id'])+'/'
        for version in range(11):
            response=self.api.patch(url,self.values(version=version,narration=f'Journal revision {version+1} for history pagination'),format='json')
            self.assertEqual(response.status_code,200,response.data)
        history=self.api.get(url+'history/?page=2').data
        self.assertEqual((history['count'],len(history['results'])),(12,2))
        for number in range(10):self.create(self.values(reference=f'JRN-QA-{number+2:03}'))
        page=self.api.get(self.base+'?page=2&date_from=2026-05-01&date_to=2026-05-01').data
        self.assertEqual((page['count'],page['pages'],len(page['results'])),(11,2,1))
        self.assertEqual(self.api.get(self.base+'?date_from=2026-06-01&date_to=2026-05-01').status_code,400)
        self.assertEqual(self.api.get(self.base+'?book='+'9'*5000).status_code,400)

    def test_account_names_are_frozen_per_revision_and_other_book_accounts_reject(self):
        draft=self.create()
        updated=self.api.patch(self.config+f"accounts/{self.debit['id']}/",configuration_tests.AccountingConfigurationTests.payload(self,'accounts',self.book['id'],code='DEBIT',name='Renamed account after draft',version=0),format='json')
        self.assertEqual(updated.status_code,200,updated.data)
        self.assertEqual(self.api.get(self.base+str(draft['id'])+'/').data['lines'][0]['account_name'],self.debit['name'])
        second=self.create(self.values(reference='JRN-QA-NEW'))
        self.assertEqual(second['lines'][0]['account_name'],'Renamed account after draft')
        book=self.configuration('books',code='SECOND')
        account=self.configuration('accounts',book['id'],code='FOREIGN-BOOK')
        values=self.values(reference='JRN-INVALID-BOOK');values['lines'][0]['account']=account['id']
        self.assertEqual(self.api.post(self.base,values,format='json').status_code,400)
        self.assertEqual(Journal.objects.count(),2)

    def test_database_draft_lines_and_history_cannot_be_tampered(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        draft=self.create()
        with tenant_scope(self.admin.pk,self.tenant.pk):
            operations=[lambda:Journal.objects.filter(pk=draft['id']).update(status='posted',version=1),
                lambda:Journal.objects.filter(pk=draft['id']).update(narration='Missing required audit record',version=1),
                lambda:JournalLine.objects.all().update(debit='999'),lambda:JournalLine.objects.all().delete(),
                lambda:JournalEvent.objects.all().update(reason='Tampered audit reason'),lambda:JournalEvent.objects.all().delete(),
                lambda:JournalLine.objects.create(manufacturer=self.tenant,book_id=self.book['id'],journal_id=draft['id'],version=0,position=4,
                    account_id=self.debit['id'],account_code=self.debit['code'],account_name=self.debit['name'],debit='1',credit='0')]
            for operation in operations:
                with self.assertRaises(DatabaseError),transaction.atomic():
                    operation()
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_raw_unbalanced_revision_cannot_receive_audit(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        with tenant_scope(self.admin.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                journal=Journal.objects.create(manufacturer=self.tenant,book_id=self.book['id'],financial_year_id=self.year['id'],reference='RAW-UNBALANCED',entry_date='2026-05-01',narration='Attempt to bypass journal balancing',created_by=self.admin)
                journal.refresh_from_db()
                for position,account,debit,credit in [(1,self.debit,'1','0'),(2,self.credit,'0','2')]:
                    JournalLine.objects.create(manufacturer=self.tenant,book_id=self.book['id'],journal=journal,version=0,position=position,account_id=account['id'],account_code=account['code'],account_name=account['name'],debit=debit,credit=credit)
                JournalEvent.objects.create(manufacturer=self.tenant,book_id=self.book['id'],journal=journal,version=0,actor=self.admin,reason='Attempt invalid raw balancing audit',client_request_id=uuid.uuid4(),request_hash='0'*64,snapshot=journals.snapshot(journal))
        self.assertEqual(Journal.objects.count(),0)

    def test_actual_restricted_role_can_save_and_has_no_unscoped_or_employee_access(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            draft=self.create();self.assertEqual(self.api.get(self.base+str(draft['id'])+'/').status_code,200)
            for user,tenant in [('', ''),(self.employee.pk,self.tenant.pk),(self.other.pk,self.foreign.pk)]:
                with tenant_scope(user,tenant):
                    for model in [Journal,JournalLine,JournalEvent]:self.assertEqual(model.objects.count(),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE');cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


class ConcurrentJournalTests(TransactionTestCase):
    configuration=JournalDraftTests.configuration
    values=JournalDraftTests.values
    create=JournalDraftTests.create

    def setUp(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency')
        configuration_tests.AccountingConfigurationTests.setUpTestData.__func__(self.__class__)
        JournalDraftTests.setUp(self)
        with connection.cursor() as cursor:cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')

    def race(self,url,payloads,method):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barrier=Barrier(2)
        def attempt(payload):
            try:
                client=APIClient();client.force_authenticate(self.admin);barrier.wait(timeout=10)
                with transaction.atomic():
                    with connections['default'].cursor() as cursor:cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                    result=getattr(client,method)(url,payload,format='json')
                    return result.status_code
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as workers:return sorted(workers.map(attempt,payloads))

    def test_simultaneous_same_save_creates_one_journal_revision(self):
        values=self.values();self.assertEqual(self.race(self.base,[values,values],'post'),[200,201])
        self.assertEqual((Journal.objects.count(),JournalLine.objects.count(),JournalEvent.objects.count()),(1,3,1))

    def test_simultaneous_edits_have_one_winner_and_one_stale_response(self):
        draft=self.create();url=self.base+str(draft['id'])+'/'
        values=[self.values(version=0,narration=f'Concurrent journal editor {number} detailed narration') for number in range(2)]
        self.assertEqual(self.race(url,values,'patch'),[200,409])
        self.assertEqual((JournalLine.objects.count(),JournalEvent.objects.count()),(6,2))
