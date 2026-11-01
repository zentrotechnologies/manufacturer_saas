from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Configuration(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    active=models.BooleanField(default=True)
    version=models.PositiveIntegerField(default=0)

    class Meta:
        abstract=True


class Book(Configuration):
    code=models.CharField(max_length=30)
    name=models.CharField(max_length=120)
    currency=models.CharField(max_length=3,default='INR')
    description=models.TextField(blank=True)

    class Meta:
        constraints=[models.UniqueConstraint(Lower('code'),'manufacturer',name='accounting_book_code'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='accounting_book_tenant'),
            models.CheckConstraint(condition=models.Q(currency='INR'),name='accounting_book_inr')]


class FinancialYear(Configuration):
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='financial_years')
    starts_on=models.DateField()
    ends_on=models.DateField()
    closed=models.BooleanField(default=False)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['book','starts_on'],name='accounting_year_once'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='accounting_year_tenant'),
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_year_book_tenant'),
            models.CheckConstraint(condition=models.Q(starts_on__lt=models.F('ends_on')),name='accounting_year_order')]


class Account(Configuration):
    TYPES=[(value,value.title()) for value in ['asset','liability','equity','income','expense']]
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='accounts')
    code=models.CharField(max_length=30)
    name=models.CharField(max_length=160)
    account_type=models.CharField(max_length=10,choices=TYPES)
    posting_allowed=models.BooleanField(default=True)
    description=models.TextField(blank=True)

    class Meta:
        constraints=[models.UniqueConstraint(Lower('code'),'book',name='accounting_account_code'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='accounting_account_tenant'),
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_account_book_key'),
            models.CheckConstraint(condition=models.Q(account_type__in=['asset','liability','equity','income','expense']),name='accounting_account_type')]


class ConfigurationEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,null=True,on_delete=models.PROTECT,related_name='events')
    financial_year=models.ForeignKey(FinancialYear,null=True,on_delete=models.PROTECT,related_name='events')
    account=models.ForeignKey(Account,null=True,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    version=models.PositiveIntegerField()
    reason=models.TextField()
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=(models.Q(book__isnull=False,financial_year__isnull=True,account__isnull=True)|models.Q(book__isnull=True,financial_year__isnull=False,account__isnull=True)|models.Q(book__isnull=True,financial_year__isnull=True,account__isnull=False)),name='accounting_event_one_target'),
            models.UniqueConstraint(fields=['book','version'],name='accounting_book_revision'),
            models.UniqueConstraint(fields=['financial_year','version'],name='accounting_year_revision'),
            models.UniqueConstraint(fields=['account','version'],name='accounting_account_revision')]


class Journal(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='journals')
    financial_year=models.ForeignKey(FinancialYear,on_delete=models.PROTECT,related_name='journals')
    reference=models.CharField(max_length=80)
    entry_date=models.DateField()
    narration=models.TextField()
    currency=models.CharField(max_length=3,default='INR')
    status=models.CharField(max_length=12,default='draft')
    version=models.PositiveIntegerField(default=0)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)

    class Meta:
        constraints=[models.UniqueConstraint(Lower('reference'),'book',name='accounting_journal_reference'),
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_journal_book_tenant'),
            models.CheckConstraint(condition=models.Q(currency='INR',status='draft'),name='accounting_journal_draft_only')]


class JournalLine(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='+')
    journal=models.ForeignKey(Journal,on_delete=models.PROTECT,related_name='lines')
    version=models.PositiveIntegerField()
    position=models.PositiveSmallIntegerField()
    account=models.ForeignKey(Account,on_delete=models.PROTECT,related_name='+')
    account_code=models.CharField(max_length=30)
    account_name=models.CharField(max_length=160)
    description=models.TextField(blank=True)
    debit=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    credit=models.DecimalField(max_digits=18,decimal_places=2,default=0)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['journal','version','position'],name='accounting_journal_line_position'),
            models.CheckConstraint(condition=models.Q(position__gte=1,position__lte=500),name='accounting_line_position_range'),
            models.CheckConstraint(condition=(models.Q(debit__gt=0,credit=0)|models.Q(credit__gt=0,debit=0)),name='accounting_line_one_side'),
            models.CheckConstraint(condition=models.Q(debit__gte=0,debit__lte='9999999999999999.99',credit__gte=0,credit__lte='9999999999999999.99'),name='accounting_line_finite_amounts')]


class JournalEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='+')
    journal=models.ForeignKey(Journal,on_delete=models.PROTECT,related_name='events')
    version=models.PositiveIntegerField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['journal','version'],name='accounting_journal_revision'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='accounting_journal_request_once')]


class Evidence(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='+')
    journal=models.ForeignKey(Journal,on_delete=models.PROTECT,related_name='evidence')
    journal_version=models.PositiveIntegerField()
    reference=models.CharField(max_length=80)
    revision=models.CharField(max_length=30)
    title=models.CharField(max_length=200)
    file=models.FileField(upload_to='accounting_evidence/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    sha256=models.CharField(max_length=64)
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(Lower('reference'),Lower('revision'),'journal',name='accounting_evidence_reference'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='accounting_evidence_request'),
            models.UniqueConstraint(fields=['id','manufacturer','book','journal'],name='accounting_evidence_tenant'),
            models.CheckConstraint(condition=models.Q(size__gte=1,size__lte=10485760,content_type__in=['application/pdf','image/png']),name='accounting_evidence_content')]


class EvidenceWithdrawal(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey(Book,on_delete=models.PROTECT,related_name='+')
    journal=models.ForeignKey(Journal,on_delete=models.PROTECT,related_name='+')
    evidence=models.OneToOneField(Evidence,on_delete=models.PROTECT,related_name='withdrawal')
    journal_version=models.PositiveIntegerField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='accounting_withdraw_request')]


from .review_models import ReviewPolicy,ReviewPolicyEvent,JournalReview,JournalReviewEvent
from .ledger_models import LedgerEntry,LedgerLine
from .posting_models import PostingPolicy,PostingPolicyEvent
