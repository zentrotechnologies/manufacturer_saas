"""Immutable manual-ledger facts, protected by explicit per-book authority."""
from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class LedgerEntry(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='ledger_entries')
    financial_year=models.ForeignKey('Accounting.FinancialYear',on_delete=models.PROTECT,related_name='ledger_entries')
    source_review=models.ForeignKey('Accounting.JournalReview',on_delete=models.PROTECT,related_name='ledger_entries')
    source_review_version=models.PositiveIntegerField()
    posting_policy_event=models.ForeignKey('Accounting.PostingPolicyEvent',null=True,on_delete=models.PROTECT,related_name='ledger_entries')
    review_snapshot=models.JSONField()
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='reversal')
    entry_date=models.DateField()
    reference=models.CharField(max_length=80)
    narration=models.TextField()
    currency=models.CharField(max_length=3,default='INR')
    debit_total=models.DecimalField(max_digits=24,decimal_places=2)
    credit_total=models.DecimalField(max_digits=24,decimal_places=2)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_ledger_tenant'),
            models.UniqueConstraint(Lower('reference'),'book',name='accounting_ledger_reference'),
            models.UniqueConstraint(fields=['source_review'],condition=models.Q(reverses__isnull=True),name='accounting_ledger_review_once'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='accounting_ledger_request_once'),
            models.CheckConstraint(condition=models.Q(currency='INR'),name='accounting_ledger_inr'),
            models.CheckConstraint(condition=models.Q(debit_total__gt=0,debit_total=models.F('credit_total')),
                name='accounting_ledger_balanced'),
            models.CheckConstraint(condition=models.Q(debit_total__lte='9999999999999999999999.99',
                credit_total__lte='9999999999999999999999.99'),name='accounting_ledger_finite'),
        ]


class LedgerLine(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='+')
    entry=models.ForeignKey(LedgerEntry,on_delete=models.PROTECT,related_name='lines')
    position=models.PositiveSmallIntegerField()
    account=models.ForeignKey('Accounting.Account',on_delete=models.PROTECT,related_name='ledger_lines')
    account_code=models.CharField(max_length=30)
    account_name=models.CharField(max_length=160)
    account_type=models.CharField(max_length=10)
    description=models.TextField(blank=True)
    debit=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    credit=models.DecimalField(max_digits=18,decimal_places=2,default=0)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['entry','position'],name='accounting_ledger_line_position'),
            models.CheckConstraint(condition=models.Q(position__gte=1,position__lte=500),name='accounting_ledger_line_range'),
            models.CheckConstraint(condition=(models.Q(debit__gt=0,credit=0)|models.Q(credit__gt=0,debit=0)),
                name='accounting_ledger_line_side'),
            models.CheckConstraint(condition=models.Q(debit__gte=0,debit__lte='9999999999999999.99',
                credit__gte=0,credit__lte='9999999999999999.99'),name='accounting_ledger_line_finite'),
            models.CheckConstraint(condition=models.Q(account_type__in=['asset','liability','equity','income','expense']),
                name='accounting_ledger_account_type'),
        ]
