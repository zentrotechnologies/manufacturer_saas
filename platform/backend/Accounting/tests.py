from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from core.testing import licensed_manufacturer
from core.models import Membership
from core.tenancy import tenant_scope
from .models import Book,FinancialYear,Account,ConfigurationEvent


class AccountingConfigurationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=get_user_model().objects.create_user(username='accounting-admin')
        cls.employee=get_user_model().objects.create_user(username='accounting-employee')
        cls.other=get_user_model().objects.create_user(username='accounting-other')
        cls.platform=get_user_model().objects.create_user(username='accounting-platform',is_superuser=True)
        cls.tenant=licensed_manufacturer(name='Accounting fixture',slug='accounting-test',industry='Manufacturing')
        cls.foreign=licensed_manufacturer(name='Foreign accounting fixture',slug='accounting-other',industry='Manufacturing')
        for user,tenant,role in [(cls.admin,cls.tenant,'admin'),(cls.employee,cls.tenant,'employee'),(cls.other,cls.foreign,'admin')]:Membership.objects.create(user=user,manufacturer=tenant,role=role)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Accounting/accounting-test/'

    def payload(self,kind,book=None,**changes):
        common={'active':True,'reason':'Configure isolated accounting validation fixture'}
        if kind=='books':common.update(code='MAIN',name='Fixture book',description='Synthetic test only')
        elif kind=='years':common.update(book_id=book,starts_on='2026-04-01',ends_on='2027-03-31',closed=False)
        else:common.update(book_id=book,code='A100',name='Fixture account',account_type='asset',posting_allowed=True,description='Synthetic account only')
        common.update(changes);return common

    def create(self,kind='books',book=None,**changes):
        result=self.api.post(self.base+kind+'/',self.payload(kind,book,**changes),format='json')
        self.assertEqual(result.status_code,201,result.data);return result.data

    def test_complete_configuration_revisions_and_exact_history(self):
        book=self.create();self.assertEqual(book['currency'],'INR')
        for kind in ['years','accounts']:
            value=self.create(kind,book['id']);url=f"{self.base}{kind}/{value['id']}/"
            update=self.api.patch(url,self.payload(kind,book['id'],version=0,active=False),format='json')
            self.assertEqual(update.status_code,200,update.data)
            self.assertEqual(update.data['version'],1)
            self.assertEqual(self.api.patch(url,self.payload(kind,book['id'],version=0),format='json').status_code,409)
            history=self.api.get(url+'history/').data
            self.assertEqual(history['count'],2)
            self.assertEqual(history['results'][0]['snapshot'],update.data)
            self.assertEqual(history['results'][1]['snapshot'],value)

    def test_identity_immutable_inactive_book_and_duplicates(self):
        book=self.create();self.assertEqual(self.api.post(self.base+'books/',self.payload('books',code='main'),format='json').status_code,409)
        url=f"{self.base}books/{book['id']}/"
        self.assertEqual(self.api.patch(url,self.payload('books',version=0,code='NEW'),format='json').status_code,400)
        account=self.create('accounts',book['id'])
        self.assertEqual(self.api.patch(f"{self.base}accounts/{account['id']}/",self.payload('accounts',book['id'],version=0,account_type='expense'),format='json').status_code,400)
        self.assertEqual(self.api.patch(url,self.payload('books',version=0,active=False),format='json').status_code,200)
        self.assertEqual(self.api.post(self.base+'years/',self.payload('years',book['id']),format='json').status_code,400)
        self.assertEqual(ConfigurationEvent.objects.count(),3)

    def test_invalid_calendar_currency_fields_and_pagination(self):
        for values in [self.payload('books',currency='USD'),self.payload('books',unexpected=True),self.payload('books',code='bad code'),[],self.payload('books',reason='x'*2001)]:
            self.assertEqual(self.api.post(self.base+'books/',values,format='json').status_code,400)
        book=self.create()
        for changes in [{'starts_on':'2026-01-01','ends_on':'2026-12-31'},{'ends_on':'2028-03-31'},{'starts_on':'20260401'}]:
            self.assertEqual(self.api.post(self.base+'years/',self.payload('years',book['id'],**changes),format='json').status_code,400)
        for index in range(11):self.create('accounts',book['id'],code=f'A{index:03}')
        rows=self.api.get(self.base+'accounts/?page=2&page_size=10&book='+str(book['id'])).data
        self.assertEqual((rows['count'],rows['pages'],len(rows['results'])),(11,2,1))
        self.assertEqual(self.api.get(self.base+'accounts/?book=bad').status_code,400)
        self.assertEqual(self.api.get(self.base+'accounts/?book='+'9'*5000).status_code,400)
        self.assertEqual(self.api.patch(self.base+'books/',{},format='json').status_code,405)
        self.assertEqual(self.api.post(self.base+f"books/{book['id']}/",{},format='json').status_code,405)

    def test_employee_foreign_and_platform_cannot_read_or_configure(self):
        book=self.create();url=f"{self.base}books/{book['id']}/"
        for user,status in [(self.employee,403),(self.other,404),(self.platform,404)]:
            self.api.force_authenticate(user)
            for target in [self.base+'books/',url,url+'history/']:
                self.assertEqual(self.api.get(target).status_code,status)
            self.assertEqual(self.api.post(self.base+'books/',self.payload('books'),format='json').status_code,status)
        self.api.force_authenticate(self.other)
        foreign=self.api.post('/api/Accounting/accounting-other/books/',self.payload('books'),format='json').data
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.post(self.base+'accounts/',self.payload('accounts',foreign['id']),format='json').status_code,404)

    def test_database_guards_prohibit_tampering_and_missing_audits(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        book=self.create();year=self.create('years',book['id'])
        with tenant_scope(self.admin.pk,self.tenant.pk):
            operations=[lambda:ConfigurationEvent.objects.all().update(reason='Rewritten history'),
                lambda:ConfigurationEvent.objects.all().delete(),
                lambda:Book.objects.filter(pk=book['id']).delete(),
                lambda:Book.objects.filter(pk=book['id']).update(name='Missing audit',version=1),
                lambda:FinancialYear.objects.filter(pk=year['id']).update(ends_on='2028-03-31',version=1)]
            for operation in operations:
                with self.assertRaises(DatabaseError),transaction.atomic():
                    operation()
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            event=ConfigurationEvent.objects.filter(book_id=book['id']).first()
            with self.assertRaises(DatabaseError),transaction.atomic():
                ConfigurationEvent.objects.create(manufacturer=self.tenant,book_id=book['id'],actor=self.admin,version=0,reason='Forged snapshot attempt',snapshot={**event.snapshot,'name':'Forged name'})

    def test_actual_restricted_role_forced_rls_and_admin_only_history(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            book=self.create();self.create('years',book['id']);self.create('accounts',book['id'])
            self.assertEqual(self.api.get(self.base+f"books/{book['id']}/history/").data['count'],1)
            for user,tenant in [('', ''),(self.employee.pk,self.tenant.pk),(self.other.pk,self.foreign.pk),(self.platform.pk,self.tenant.pk)]:
                with tenant_scope(user,tenant):
                    for model in [Book,FinancialYear,Account,ConfigurationEvent]:self.assertEqual(model.objects.count(),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                    cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')

    def test_history_is_paginated_and_preserves_every_saved_revision(self):
        book=self.create();url=f"{self.base}books/{book['id']}/"
        for version in range(11):
            result=self.api.patch(url,self.payload('books',version=version,name=f'Fixture revision {version+1}'),format='json')
            self.assertEqual(result.status_code,200,result.data)
        history=self.api.get(url+'history/?page=2&page_size=10').data
        self.assertEqual((history['count'],history['pages'],len(history['results'])),(12,2,2))
        self.assertEqual([event['version'] for event in history['results']],[1,0])
        self.assertEqual(history['results'][-1]['snapshot']['name'],'Fixture book')

    def test_raw_database_inserts_cannot_bypass_calendar_currency_or_tenant_checks(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        book=self.create()
        with tenant_scope(self.admin.pk,self.tenant.pk):
            attempts=[lambda:Book.objects.create(manufacturer=self.tenant,code='USD',name='Invalid currency book',currency='USD'),
                lambda:FinancialYear.objects.create(manufacturer=self.tenant,book_id=book['id'],starts_on='2026-01-01',ends_on='2026-12-31'),
                lambda:FinancialYear.objects.create(manufacturer=self.tenant,book_id=book['id'],starts_on='2026-04-01',ends_on='2028-03-31'),
                lambda:Account.objects.create(manufacturer=self.foreign,book_id=book['id'],code='FOREIGN',name='Foreign tenant attempt',account_type='asset')]
            for operation in attempts:
                with self.assertRaises(DatabaseError),transaction.atomic():operation()
        self.assertEqual(Book.objects.count(),1)
        self.assertEqual(FinancialYear.objects.count(),0)
        self.assertEqual(Account.objects.count(),0)
