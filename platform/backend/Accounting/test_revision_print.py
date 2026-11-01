from django.test import TestCase
from django.db import connection
from core.tenancy import tenant_scope
from . import test_journals as fixtures
from . import tests as configuration
from .models import Journal,JournalEvent


class SavedJournalRevisionTests(TestCase):
    setUpTestData=classmethod(fixtures.JournalDraftTests.setUpTestData.__func__)
    configuration=fixtures.JournalDraftTests.configuration
    values=fixtures.JournalDraftTests.values
    create=fixtures.JournalDraftTests.create

    def setUp(self):
        fixtures.JournalDraftTests.setUp(self)
        self.draft=self.create();self.url=self.base+str(self.draft['id'])+'/revisions/'

    def test_selected_saved_revision_does_not_follow_later_header_or_account_changes(self):
        renamed=self.api.patch(self.config+f"accounts/{self.debit['id']}/",configuration.AccountingConfigurationTests.payload(self,'accounts',self.book['id'],code='DEBIT',name='New account display name',version=0),format='json')
        self.assertEqual(renamed.status_code,200,renamed.data)
        year=self.configuration('years',self.book['id'],starts_on='2027-04-01',ends_on='2028-03-31')
        updated=self.api.patch(self.base+str(self.draft['id'])+'/',self.values(version=0,entry_date='2027-05-01',financial_year_id=year['id'],narration='Newer draft narration in a different financial year'),format='json')
        self.assertEqual(updated.status_code,200,updated.data)
        old=self.api.get(self.url+'0/').data;new=self.api.get(self.url+'1/').data
        self.assertEqual(old['snapshot']['narration'],self.draft['narration'])
        self.assertEqual(old['snapshot']['lines'][0]['account_name'],self.debit['name'])
        self.assertEqual(old['financial_year']['starts_on'],'2026-04-01')
        self.assertEqual(new['financial_year']['starts_on'],'2027-04-01')
        self.assertEqual(new['snapshot']['lines'][0]['account_name'],'New account display name')
        self.assertEqual((old['snapshot']['version'],old['current_version']),(0,1))
        self.assertEqual(old['snapshot']['debit_total'],'0.30')

    def test_profile_and_book_labels_are_explicitly_current_and_no_store(self):
        self.tenant.legal_name='Current fixture legal name';self.tenant.save(update_fields=['legal_name'])
        response=self.api.patch(self.config+f"books/{self.book['id']}/",configuration.AccountingConfigurationTests.payload(self,'books',version=0,name='Current book label'),format='json')
        self.assertEqual(response.status_code,200,response.data)
        response=self.api.get(self.url+'0/');self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response['Cache-Control'],'private, no-store')
        self.assertTrue(response.data['display_profiles_are_current'])
        self.assertEqual(response.data['manufacturer']['legal_name'],'Current fixture legal name')
        self.assertEqual(response.data['book']['name'],'Current book label')
        self.assertEqual(response.data['actor_id'],self.admin.pk)
        self.assertEqual(response.data['reason'],self.values()['reason'])
        self.assertEqual(Journal.objects.count(),1);self.assertEqual(JournalEvent.objects.count(),1)

    def test_missing_versions_do_not_silently_print_latest_and_writes_are_rejected(self):
        for version in ['1','9999999999999999999']:
            self.assertEqual(self.api.get(self.url+version+'/').status_code,404)
        self.assertEqual(self.api.post(self.url+'0/',{},format='json').status_code,405)
        self.assertEqual(self.api.patch(self.url+'0/',{},format='json').status_code,405)
        self.assertEqual(self.api.delete(self.url+'0/').status_code,405)

    def test_employee_foreign_platform_and_anonymous_accounts_have_no_print_data(self):
        for user,status in [(self.employee,403),(self.other,404),(self.platform,404)]:
            self.api.force_authenticate(user);self.assertEqual(self.api.get(self.url+'0/').status_code,status)
        self.api.force_authenticate(None);self.assertEqual(self.api.get(self.url+'0/').status_code,401)

    def test_actual_restricted_role_can_read_only_its_authorized_revision(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            response=self.api.get(self.url+'0/');self.assertEqual(response.status_code,200,response.data)
            self.assertEqual(response.data['snapshot']['reference'],self.draft['reference'])
            with tenant_scope('',''):self.assertEqual(JournalEvent.objects.count(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')

    def test_large_split_amounts_are_preserved_as_exact_strings(self):
        if connection.vendor!='postgresql':self.skipTest('Exact production Decimal storage requires PostgreSQL')
        maximum='9999999999999999.99'
        lines=[{'account':self.debit['id'],'debit':maximum} for _ in range(2)]+[{'account':self.credit['id'],'credit':maximum} for _ in range(2)]
        saved=self.create(self.values(reference='PRINT-LARGE-EXACT',lines=lines))
        response=self.api.get(self.base+str(saved['id'])+'/revisions/0/')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['snapshot']['debit_total'],'19999999999999999.98')
        self.assertEqual(response.data['snapshot']['credit_total'],'19999999999999999.98')
        self.assertEqual(response.data['snapshot']['lines'][0]['debit'],maximum)
