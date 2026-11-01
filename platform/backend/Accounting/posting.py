"""Explicit manual posting authority and exactly-once immutable ledger creation."""
from copy import deepcopy
from django.db import connection,transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from core.models import Membership
from .models import Book,FinancialYear,Account,Journal,JournalReview,LedgerEntry,LedgerLine,PostingPolicy,PostingPolicyEvent
from .reviews import require_admin,review_snapshot,reviewer_records,request_fingerprint
from .services import StaleConfiguration
from .journals import RequestConflict
from .validation import accounting_date

POLICY_FIELDS=['id','book_id','active','posting_memberships','reversal_memberships','allow_contributors',
    'allow_reviewers','allow_original_poster_reverse','version']


def policy_snapshot(policy):return {key:getattr(policy,key) for key in POLICY_FIELDS}


def assignments(tenant,selected,active,field):
    if not isinstance(selected,list) or len(selected)>20 or any(type(value) is not int or value<1 for value in selected) or len(selected)!=len(set(selected)):
        raise ValidationError({field:'Select at most20 different manufacturer administrators.'})
    rows=Membership.objects.filter(manufacturer=tenant,pk__in=selected)
    if active:rows=rows.filter(active=True,user__is_active=True,role='admin')
    if set(rows.values_list('pk',flat=True))!=set(selected) or (active and not selected):
        raise ValidationError({field:'An enabled policy requires active administrators from this manufacturer in both authority lists.'})
    return sorted(selected)


@transaction.atomic
def save_policy(member,values,book_id):
    require_admin(member)
    values=dict(values);reason=values.pop('reason');version=values.pop('version',None)
    book=get_object_or_404(Book.objects.select_for_update(),pk=book_id,manufacturer=member.manufacturer)
    if values['active'] and not book.active:raise ValidationError('Reactivate the book before enabling manual posting.')
    for field in ['posting_memberships','reversal_memberships']:
        values[field]=assignments(member.manufacturer,values[field],values['active'],field)
    policy=PostingPolicy.objects.select_for_update().filter(book=book,manufacturer=member.manufacturer).first()
    if policy:
        if version is None or version!=policy.version:raise StaleConfiguration('Posting authority changed. Refresh before saving the policy.')
        policy.version+=1
    else:
        if version is not None:raise ValidationError('A new posting policy has no previous version.')
        policy=PostingPolicy(manufacturer=member.manufacturer,book=book)
    for key,value in values.items():setattr(policy,key,value)
    policy.save()
    PostingPolicyEvent.objects.create(manufacturer=member.manufacturer,book=book,policy=policy,version=policy.version,
        actor=member.user,reason=reason,snapshot={**policy_snapshot(policy),
            'posters':reviewer_records(member.manufacturer,policy.posting_memberships),
            'reversers':reviewer_records(member.manufacturer,policy.reversal_memberships)})
    return policy


def authority_reasons(member,policy,frozen,original=None):
    if policy is None or not policy.active:return ['An administrator must explicitly enable a posting policy for this book.']
    reasons=[]
    selected=policy.reversal_memberships if original else policy.posting_memberships
    if member.pk not in selected:reasons.append('You are not assigned the required posting or reversal authority.')
    if not policy.allow_contributors and member.user_id in frozen['source_snapshot']['contributors']:
        reasons.append('This policy requires an actor who did not contribute to the journal or its retained evidence.')
    if not policy.allow_reviewers and any(vote['actor']==member.user_id for vote in frozen['votes']):
        reasons.append('This policy separates the approval voters from posting and reversal actors.')
    if original and not policy.allow_original_poster_reverse and original.actor_id==member.user_id:
        reasons.append('A different authorised administrator must reverse the original poster’s entry.')
    return reasons


def locked_policy(member,book,version):
    policy=PostingPolicy.objects.select_for_update().filter(book=book,manufacturer=member.manufacturer).first()
    if not policy or not policy.active:raise ValidationError('An active explicitly configured posting policy is required.')
    if policy.version!=version:raise StaleConfiguration('Posting authority changed. Refresh the preview before submitting.')
    return policy


def eligible_accounts(member,book,source):
    ids={line['account_id'] for line in source}
    accounts={row.pk:row for row in Account.objects.select_for_update().filter(manufacturer=member.manufacturer,book=book,pk__in=ids).order_by('pk')}
    if len(accounts)!=len(ids) or any(not row.active or not row.posting_allowed for row in accounts.values()):
        raise ValidationError('Every retained account must be an active posting account in the same book.')
    return accounts


def retry(member,request_id,fingerprint):
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',[f'accounting-ledger:{member.manufacturer_id}:{request_id}'])
    existing=LedgerEntry.objects.filter(manufacturer=member.manufacturer,client_request_id=request_id).first()
    if existing:
        if existing.request_hash!=fingerprint:raise RequestConflict('This ledger action identifier belongs to different details or another actor.')
        return existing


def record_lines(member,entry,source,accounts):
    for line in source:
        LedgerLine.objects.create(manufacturer=member.manufacturer,book_id=entry.book_id,entry=entry,
            account_type=accounts[line['account_id']].account_type,**line)


@transaction.atomic
def post_review(member,review_id,values):
    require_admin(member)
    values=dict(values);request_id=values.pop('client_request_id')
    fingerprint=request_fingerprint({'action':'post','review_id':review_id,'actor_id':member.user_id,**values})
    existing=retry(member,request_id,fingerprint)
    if existing:return existing,False
    reviewed=get_object_or_404(JournalReview,pk=review_id,manufacturer=member.manufacturer)
    book=get_object_or_404(Book.objects.select_for_update(),pk=reviewed.book_id,manufacturer=member.manufacturer,active=True)
    policy=locked_policy(member,book,values['policy_version'])
    source=reviewed.source_snapshot['journal']
    year=get_object_or_404(FinancialYear.objects.select_for_update(),pk=source['financial_year_id'],book=book,manufacturer=member.manufacturer)
    if not year.active or year.closed:raise ValidationError('Reopen the active source financial year before posting.')
    journal=get_object_or_404(Journal.objects.select_for_update(),pk=reviewed.journal_id,book=book,manufacturer=member.manufacturer)
    reviewed=get_object_or_404(JournalReview.objects.select_for_update(of=('self',)).select_related('policy_event__policy'),pk=review_id,manufacturer=member.manufacturer)
    if reviewed.version!=values['review_version']:raise StaleConfiguration('The reviewed source changed. Refresh before posting.')
    if reviewed.status!='approved' or journal.version!=reviewed.journal_version:raise ValidationError('The current saved journal revision must have an approved review.')
    review_policy=reviewed.policy_event.policy
    if not review_policy.active or review_policy.version!=reviewed.policy_event.version:
        raise ValidationError('The review approval policy changed. Resolve and resubmit the source review first.')
    if LedgerEntry.objects.filter(source_review=reviewed,reverses__isnull=True).exists():raise RequestConflict('This review already has a retained ledger entry. Open that entry instead.')
    frozen=review_snapshot(reviewed);reasons=authority_reasons(member,policy,frozen)
    if reasons:raise ValidationError(reasons)
    source=frozen['source_snapshot']['journal'];accounts=eligible_accounts(member,book,source['lines'])
    entry=LedgerEntry.objects.create(manufacturer=member.manufacturer,book=book,financial_year=year,source_review=reviewed,
        source_review_version=reviewed.version,posting_policy_event=policy.events.get(version=policy.version),review_snapshot=deepcopy(frozen),
        entry_date=source['entry_date'],reference=source['reference'],narration=source['narration'],currency='INR',
        debit_total=source['debit_total'],credit_total=source['credit_total'],actor=member.user,reason=values['reason'],
        client_request_id=request_id,request_hash=fingerprint)
    record_lines(member,entry,source['lines'],accounts)
    return entry,True


@transaction.atomic
def reverse_entry(member,entry_id,values):
    require_admin(member)
    values=dict(values);request_id=values.pop('client_request_id')
    fingerprint=request_fingerprint({'action':'reverse','entry_id':entry_id,'actor_id':member.user_id,**values})
    existing=retry(member,request_id,fingerprint)
    if existing:return existing,False
    original=get_object_or_404(LedgerEntry,pk=entry_id,manufacturer=member.manufacturer)
    book=get_object_or_404(Book.objects.select_for_update(),pk=original.book_id,manufacturer=member.manufacturer,active=True)
    policy=locked_policy(member,book,values['policy_version'])
    year=get_object_or_404(FinancialYear.objects.select_for_update(),pk=values['financial_year_id'],book=book,manufacturer=member.manufacturer)
    day=accounting_date(values['entry_date'],'entry_date')
    if not year.active or year.closed or not year.starts_on<=day<=year.ends_on:raise ValidationError('Choose a reversal date in the selected active open financial year.')
    # Immutable originals need no UPDATE privilege or row lock. The book lock
    # serializes reversal creation and the unique link independently enforces it.
    original=get_object_or_404(LedgerEntry,pk=entry_id,manufacturer=member.manufacturer)
    if original.reverses_id:raise ValidationError('Only an original ledger entry can be reversed; create a separately reviewed correction instead.')
    if LedgerEntry.objects.filter(reverses=original).exists():raise RequestConflict('This original already has a retained reversal.')
    if day<original.entry_date:raise ValidationError({'entry_date':'A reversal cannot precede the original entry date.'})
    reasons=authority_reasons(member,policy,original.review_snapshot,original)
    if reasons:raise ValidationError(reasons)
    source=[{key:getattr(line,key) for key in ['position','account_id','account_code','account_name','description','debit','credit']}
        for line in original.lines.order_by('position')]
    for line in source:line['debit'],line['credit']=line['credit'],line['debit']
    accounts=eligible_accounts(member,book,source)
    entry=LedgerEntry.objects.create(manufacturer=member.manufacturer,book=book,financial_year=year,
        source_review_id=original.source_review_id,source_review_version=original.source_review_version,
        posting_policy_event=policy.events.get(version=policy.version),review_snapshot=deepcopy(original.review_snapshot),reverses=original,
        entry_date=day,reference=values['reference'],narration=values['narration'],currency='INR',
        debit_total=original.credit_total,credit_total=original.debit_total,actor=member.user,reason=values['reason'],
        client_request_id=request_id,request_hash=fingerprint)
    record_lines(member,entry,source,accounts)
    return entry,True
