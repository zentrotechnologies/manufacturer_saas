from datetime import date,datetime
from decimal import Decimal,localcontext
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from .validation import balanced_lines,money,posting_period,base_currency,financial_year,financial_year_for


class JournalValidationTests(SimpleTestCase):
    def lines(self):return [{'account':1,'debit':'0.10'},{'account':1,'debit':'0.20'},{'account':2,'credit':'0.30'}]

    def test_split_lines_balance_without_float_arithmetic(self):
        lines,total=balanced_lines(self.lines())
        self.assertEqual(total,Decimal('.30'))
        self.assertEqual([line['position'] for line in lines],[1,2,3])
        self.assertEqual(lines[0]['credit'],Decimal('0.00'))

    def test_fractional_cents_and_nonfinite_negative_boolean_or_float_amounts_fail(self):
        for value in ['1.001','NaN','Infinity','-0.01',True,0.1,None,'not money','1e9999999999']:
            with self.subTest(value=str(value)),self.assertRaises(ValidationError):money(value,'amount')
        self.assertEqual(money('1.000','amount'),Decimal('1.00'))
        self.assertEqual(str(money('-0.00','amount')),'0.00')

    def test_total_uses_its_own_sufficient_decimal_precision(self):
        maximum='9999999999999999.99'
        values=[{'account':1,'debit':maximum} for _ in range(250)]+[{'account':2,'credit':maximum} for _ in range(250)]
        with localcontext() as context:
            context.prec=4
            _,total=balanced_lines(values)
        self.assertEqual(str(total),'2499999999999999997.50')

    def test_unbalanced_or_empty_or_double_sided_lines_are_rejected(self):
        cases=[[],[{'account':1,'debit':'1'}],
            [{'account':1,'debit':'1'},{'account':2,'credit':'.99'}],
            [{'account':1,'debit':'1','credit':'1'},{'account':2,'credit':'1'}],
            [{'account':1},{'account':2,'credit':'1'}]]
        for values in cases:
            with self.subTest(lines=values),self.assertRaises(ValidationError):balanced_lines(values)

    def test_strict_accounts_fields_and_descriptions(self):
        for change in [{'account':True},{'account':0},{'account':'1;DROP'},{'account':2**63},{'description':{}},{'unexpected':'ignored'}]:
            values=[{'account':1,'debit':'1',**change},{'account':2,'credit':'1'}]
            with self.subTest(change=change),self.assertRaises(ValidationError):balanced_lines(values)

    def test_period_boundaries_are_inclusive_and_closed_periods_reject(self):
        period={'starts_on':'2026-04-01','ends_on':'2027-03-31','closed':False}
        for value in ['2026-04-01','2027-03-31']:
            self.assertIsInstance(posting_period(value,**period),date)
        for value in ['2026-03-31','2027-04-01','bad',datetime(2026,5,1),'0001-01-01']:
            with self.subTest(value=str(value)),self.assertRaises(ValidationError):posting_period(value,**period)
        with self.assertRaises(ValidationError):posting_period('2026-05-01',**{**period,'closed':True})


class ConfirmedAccountingCalendarTests(SimpleTestCase):
    def test_base_currency_is_inr_and_other_configuration_is_rejected(self):
        self.assertEqual(base_currency(),'INR')
        self.assertEqual(base_currency('INR'),'INR')
        for value in ['USD','inr','',None,True]:
            with self.subTest(value=value),self.assertRaises(ValidationError):base_currency(value)

    def test_march_april_boundary_and_leap_day(self):
        for value in ['2026-04-01','2027-03-31','2026-10-25']:
            self.assertEqual(financial_year_for(value),(date(2026,4,1),date(2027,3,31)))
        self.assertEqual(financial_year_for('2026-03-31'),(date(2025,4,1),date(2026,3,31)))
        self.assertEqual(financial_year_for('2024-02-29'),(date(2023,4,1),date(2024,3,31)))

    def test_only_complete_april_march_financial_years_are_valid(self):
        self.assertEqual(financial_year('2026-04-01','2027-03-31'),(date(2026,4,1),date(2027,3,31)))
        for start,end in [('2026-01-01','2026-12-31'),('2026-04-02','2027-03-31'),('2026-04-01','2028-03-31'),('9998-04-01','9998-12-31')]:
            with self.subTest(start=start,end=end),self.assertRaises(ValidationError):financial_year(start,end)

    def test_strict_dates_and_complete_year_bounds(self):
        for value in ['20260401','2026-W14-3',datetime(2026,4,1),True,'1900-01-01','9998-04-01']:
            with self.subTest(value=str(value)),self.assertRaises(ValidationError):financial_year_for(value)

    def test_posting_period_can_be_monthly_within_the_annual_calendar(self):
        self.assertEqual(posting_period('2026-04-30',starts_on='2026-04-01',ends_on='2026-04-30',closed=False),date(2026,4,30))
