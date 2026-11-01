from decimal import Decimal
from django.db import connection,transaction
from django.test import TestCase
from core.tenancy import tenant_scope
from . import test_ledger_facts as fixtures,tests as configuration_fixtures


class LedgerReportTests(TestCase):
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
        self.reports=self.config+'ledger/'

    def ledger(self,original=None,**changes):
        with tenant_scope(self.admin.pk,self.tenant.pk):
            entry=self.entry(original,**changes);self.lines(entry);self.complete();return entry

    def report(self,kind='entries',expected=200,**changes):
        values={'book':self.book['id'],'date_from':'2026-04-01','date_to':'2027-03-31'}
        if kind=='statement':values['account']=self.debit['id']
        values.update(changes)
        response=self.api.get(self.reports+kind+'/',values)
        self.assertEqual(response.status_code,expected,getattr(response,'data',None))
        if expected==200:
            self.assertEqual(response['Cache-Control'],'private, no-store')
            return response.data
        return response

    def next_entry(self,reference='SECOND',**changes):
        draft=self.create(self.values(reference=reference,**changes));review,_=self.submit(draft)
        self.approved,_=self.decide(review);self.api.force_authenticate(self.admin)
        return self.ledger()

    def test_original_and_reversal_are_visible_at_their_own_dates_with_exact_totals(self):
        original=self.ledger();reversal=self.ledger(original)
        may=self.report(date_to='2026-05-31')
        self.assertEqual((may['count'],may['results'][0]['id'],may['results'][0]['kind']),(1,original.pk,'original'))
        self.assertEqual(may['results'][0]['reversal_id'],reversal.pk)
        self.assertEqual(may['totals']['debit'],'0.30')
        june=self.report(date_from='2026-06-01',date_to='2026-06-30')
        self.assertEqual((june['count'],june['results'][0]['kind'],june['results'][0]['reverses_id']),(1,'reversal',original.pk))
        all_rows=self.report();self.assertEqual(all_rows['totals']['debit'],'0.60')
        detail=self.api.get(self.reports+f'entries/{original.pk}/?page_size=10')
        self.assertEqual(detail.status_code,200,detail.data)
        self.assertEqual(detail.data['lines']['count'],3)
        self.assertEqual(detail.data['entry']['source_journal']['version'],0)
        self.assertEqual(detail.data['entry']['reversal_id'],reversal.pk)

    def test_statement_opening_period_and_running_balances_include_all_split_lines(self):
        original=self.ledger();self.ledger(original)
        may=self.report('statement',date_from='2026-05-02',date_to='2026-05-31')
        self.assertEqual(may['count'],0)
        self.assertEqual(may['totals'],{'opening':'0.30','debit':'0.00','credit':'0.00','closing':'0.30'})
        june=self.report('statement',date_from='2026-06-01',date_to='2026-06-30')
        self.assertEqual(june['totals'],{'opening':'0.30','debit':'0.00','credit':'0.30','closing':'0.00'})
        self.assertEqual([r['running_balance'] for r in june['results']],['0.20','0.00'])
        credit=self.report('statement',account=self.credit['id'],date_to='2026-05-31')
        self.assertEqual((credit['results'][0]['running_balance'],credit['totals']['closing']),('-0.30','-0.30'))

    def test_trial_balance_uses_all_accounts_for_totals_despite_search_and_zero_filter(self):
        original=self.ledger();self.configuration('accounts',self.book['id'],code='UNUSED',name='Unused grouping account',posting_allowed=False)
        result=self.report('trial-balance',date_to='2026-05-31',search='DEBIT')
        self.assertEqual(result['count'],1)
        self.assertTrue(result['totals']['balanced'])
        self.assertEqual((result['totals']['closing_debit'],result['totals']['closing_credit']),('0.30','0.30'))
        self.assertEqual(result['results'][0]['closing'],'0.30')
        self.assertEqual(result['totals']['accounts'],3)
        self.assertEqual(self.report('trial-balance',include_zero='1')['count'],3)
        self.ledger(original)
        self.assertEqual(self.report('trial-balance',date_from='2026-07-01',include_zero='0')['count'],0)

    def test_pagination_has_stable_cross_page_running_balances_and_clamps_to_last_page(self):
        self.ledger()
        for number in range(6):self.next_entry(reference=f'PAGINATED-{number}')
        first=self.report('statement',page='1')
        second=self.report('statement',page='999')
        self.assertEqual((first['count'],first['pages'],len(first['results'])),(14,2,10))
        self.assertEqual((second['page'],len(second['results'])),(2,4))
        self.assertEqual((first['results'][-1]['running_balance'],second['results'][0]['running_balance']),('1.50','1.60'))
        self.assertEqual(second['totals']['closing'],'2.10')

    def test_financial_amounts_remain_exact_above_javascript_integer_precision(self):
        amount='9999999999999999.99'
        self.next_entry('EXACT-LARGE',lines=[{'account':self.debit['id'],'debit':amount},{'account':self.credit['id'],'credit':amount}])
        statement=self.report('statement')
        self.assertEqual(statement['totals']['closing'],amount)
        self.assertEqual(statement['results'][0]['running_balance'],amount)
        trial=self.report('trial-balance')
        self.assertEqual((trial['totals']['closing_debit'],trial['totals']['closing_credit']),(amount,amount))

    def test_inactive_and_renamed_accounts_keep_history_but_trial_labels_are_current(self):
        self.ledger()
        payload=configuration_fixtures.AccountingConfigurationTests.payload(self,'accounts',self.book['id'],code='DEBIT',version=0,
            name='Renamed inactive financial account',active=False,posting_allowed=False)
        changed=self.api.patch(self.config+f"accounts/{self.debit['id']}/",payload,format='json')
        self.assertEqual(changed.status_code,200,changed.data)
        statement=self.report('statement')
        self.assertFalse(statement['scope']['account']['active'])
        self.assertEqual(statement['results'][0]['account_name'],'Fixture account')
        trial=self.report('trial-balance',search='Renamed')
        self.assertEqual(trial['results'][0]['name'],'Renamed inactive financial account')
        self.assertFalse(trial['results'][0]['posting_allowed'])
        self.assertEqual(trial['results'][0]['closing'],'0.30')

    def test_invalid_filters_cross_book_employee_foreign_and_writes_are_rejected(self):
        original=self.ledger()
        for kind,changes in [('entries',{'account':self.debit['id']}),('statement',{'search':'hidden-running-lines'}),
                ('entries',{'date_from':'20260501'}),('entries',{'date_to':'2026-03-01'}),('entries',{'page':'1.0'}),
                ('entries',{'page_size':'100'}),('trial-balance',{'include_zero':'yes'}),('entries',{'book':'9'*2000})]:
            self.report(kind,expected=400,**changes)
        response=self.api.get(self.reports+'entries/?book=1&book=2&date_from=2026-04-01&date_to=2027-03-31')
        self.assertEqual(response.status_code,400)
        book=self.configuration('books',code='OTHER')
        self.report('statement',expected=404,book=book['id'])
        self.assertEqual(self.report(book=book['id'])['count'],0)
        self.assertEqual(self.api.post(self.reports+'entries/',{},format='json').status_code,405)
        self.api.force_authenticate(self.employee);self.report(expected=403)
        self.assertEqual(self.api.get(self.reports+f'entries/{original.pk}/').status_code,403)
        self.api.force_authenticate(self.other);self.report(expected=404)

    def test_actual_restricted_role_reports_obey_tenant_boundaries_and_do_not_change_facts(self):
        original=self.ledger()
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            self.assertEqual(self.report()['count'],1)
            self.assertEqual(self.report('statement')['totals']['closing'],'0.30')
            self.assertTrue(self.report('trial-balance')['totals']['balanced'])
            self.assertEqual(self.api.get(self.reports+f'entries/{original.pk}/').status_code,200)
            self.api.force_authenticate(self.other);self.report(expected=404)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')

    def test_entry_detail_line_pages_and_unsupported_write_methods(self):
        lines=[{'account':self.debit['id'] if n<6 else self.credit['id'],
            'debit':'0.10' if n<6 else '0','credit':'0' if n<6 else '0.10',
            'description':f'Retained detail line {n+1}'} for n in range(12)]
        entry=self.next_entry('DETAIL-PAGES',lines=lines)
        url=self.reports+f'entries/{entry.pk}/'
        detail=self.api.get(url+'?page=2&page_size=10')
        self.assertEqual(detail.status_code,200,detail.data)
        self.assertEqual((detail.data['lines']['count'],detail.data['lines']['page']), (12,2))
        self.assertEqual([row['position'] for row in detail.data['lines']['results']],[11,12])
        self.assertEqual(self.api.get(url+'?page_size=50').data['lines']['count'],12)
        self.assertEqual(self.api.get(url+'?unknown=1').status_code,400)
        self.assertEqual(self.api.patch(url,{},format='json').status_code,405)
