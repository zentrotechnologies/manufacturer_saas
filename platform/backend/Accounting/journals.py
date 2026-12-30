import hashlib,json
from decimal import Decimal,localcontext
from django.db import transaction,connection
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied,ValidationError,APIException
from .models import Book,FinancialYear,Account,Journal,JournalLine,JournalEvent,LedgerEntry
from django.db.models import OuterRef,Subquery
from .validation import balanced_lines,posting_period
from .services import StaleConfiguration
from core.audit_remarks import audit_remark, require_manual_reason


class RequestConflict(APIException):
    status_code=409
    default_detail='This save identifier was already used for different journal details. Refresh before starting a new save.'


def snapshot(journal):
    lines=[]
    with localcontext() as context:
        context.prec=40
        debit=credit=Decimal('0.00')
        for line in journal.lines.filter(version=journal.version).order_by('position'):
            lines.append({'position':line.position,'account_id':line.account_id,'account_code':line.account_code,'account_name':line.account_name,
                'description':line.description,'debit':f'{line.debit:.2f}','credit':f'{line.credit:.2f}'})
            debit+=line.debit;credit+=line.credit
    return {'id':journal.pk,'book_id':journal.book_id,'financial_year_id':journal.financial_year_id,'reference':journal.reference,
        'entry_date':journal.entry_date.isoformat(),'narration':journal.narration,'currency':journal.currency,'status':journal.status,
        'version':journal.version,'created_by_id':journal.created_by_id,'lines':lines,'debit_total':f'{debit:.2f}','credit_total':f'{credit:.2f}'}


def summary(journal):
    result=snapshot(journal);result['line_count']=len(result.pop('lines'))
    result.update(book_code=journal.book.code,book_name=journal.book.name,year_label=f'{journal.financial_year.starts_on} → {journal.financial_year.ends_on}')
    result.update(ledger_entry_id=getattr(journal,'ledger_entry_id',None),ledger_reversal_id=getattr(journal,'ledger_reversal_id',None))
    return result


def with_posting(rows):
    entries=LedgerEntry.objects.filter(source_review__journal_id=OuterRef('pk'),reverses__isnull=True)
    return rows.annotate(ledger_entry_id=Subquery(entries.values('id')[:1]),
        ledger_reversal_id=Subquery(entries.values('reversal__id')[:1]))


@transaction.atomic
def save(member,values,pk=None):
    if member.role!='admin':raise PermissionDenied('Manufacturer Admin required. Accounting employee roles remain pending.')
    values=dict(values);request_id=values.pop('client_request_id');reason=audit_remark(values.pop('reason'));version=values.pop('version',None)
    lines,_=balanced_lines(values.pop('lines'))
    canonical={'journal_id':pk,'version':version,'reason':reason,**values,
        'lines':[{**line,'debit':f"{line['debit']:.2f}",'credit':f"{line['credit']:.2f}"} for line in lines]}
    fingerprint=hashlib.sha256(json.dumps(canonical,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",[f'accounting-request:{member.manufacturer_id}:{request_id}'])
    previous=JournalEvent.objects.filter(manufacturer=member.manufacturer,client_request_id=request_id).select_related('journal').first()
    if previous:
        if previous.request_hash!=fingerprint:raise RequestConflict()
        return {**previous.snapshot,'replayed':True,'latest_version':previous.journal.version},False
    book=get_object_or_404(Book.objects.select_for_update(),pk=values['book_id'],manufacturer=member.manufacturer)
    if not book.active:raise ValidationError({'book_id':'This book is inactive.'})
    year=get_object_or_404(FinancialYear.objects.select_for_update(),pk=values['financial_year_id'],book=book,manufacturer=member.manufacturer)
    if not year.active:raise ValidationError({'financial_year_id':'This financial year is inactive.'})
    if year.closed:raise ValidationError({'financial_year_id':'Choose an open financial year for this draft.'})
    try:posting_period(values['entry_date'],starts_on=year.starts_on,ends_on=year.ends_on,closed=False)
    except ValidationError as error:
        raise ValidationError({'entry_date':error.detail.get('posted_on',error.detail)})
    if pk is None:
        if version is not None:raise ValidationError({'version':'A new journal has no previous version.'})
        journal=Journal(manufacturer=member.manufacturer,created_by=member.user)
    else:
        journal=get_object_or_404(Journal.objects.select_for_update(),pk=pk,manufacturer=member.manufacturer)
        if version is None or journal.version!=version:raise StaleConfiguration('This journal changed. Refresh before saving.')
        if journal.book_id!=book.pk:raise ValidationError({'book_id':'A saved journal stays in its original book.'})
        if journal.status!='draft':raise ValidationError({'status':'Only draft journals may be edited.'})
        from .reviews import ensure_editable
        ensure_editable(journal)
        journal.version+=1
    accounts={account.pk:account for account in Account.objects.select_for_update().filter(manufacturer=member.manufacturer,book=book,pk__in={line['account'] for line in lines}).order_by('pk')}
    for line in lines:
        account=accounts.get(line['account'])
        if not account or not account.active or not account.posting_allowed:
            raise ValidationError({f"lines.{line['position']}.account":'Choose an active posting account from this book.'})
    for key,value in values.items():setattr(journal,key,value)
    journal.save();journal.refresh_from_db()
    for line in lines:
        account=accounts[line.pop('account')]
        JournalLine.objects.create(manufacturer=member.manufacturer,book=book,journal=journal,version=journal.version,account=account,
            account_code=account.code,account_name=account.name,**line)
    saved=snapshot(journal)
    JournalEvent.objects.create(manufacturer=member.manufacturer,book=book,journal=journal,version=journal.version,actor=member.user,
        reason=reason,client_request_id=request_id,request_hash=fingerprint,snapshot=saved)
    return {**saved,'replayed':False,'latest_version':journal.version},True
