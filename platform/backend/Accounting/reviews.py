import hashlib,json
from django.db import transaction,connection
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError,PermissionDenied
from core.models import Membership
from .models import Book,FinancialYear,Journal,JournalEvent,Evidence,ReviewPolicy,ReviewPolicyEvent,JournalReview,JournalReviewEvent
from .services import StaleConfiguration
from .journals import RequestConflict
from .review_rules import reviewer_selection,review_decision
from core.audit_remarks import audit_remark, require_manual_reason


def policy_snapshot(policy):
    return {key:getattr(policy,key) for key in ['id','book_id','active','mode','allow_contributors','reviewer_memberships','version']}


def review_snapshot(review):
    return {key:getattr(review,key) for key in ['id','book_id','journal_id','journal_version','policy_event_id','created_by_id',
        'source_snapshot','status','version','votes']}


def administrators(tenant):
    return Membership.objects.filter(manufacturer=tenant,active=True,user__is_active=True,role='admin').select_related('user').order_by('id')


def reviewer_records(tenant,selected):
    return [{'membership_id':row.pk,'user_id':row.user_id,'username':row.user.username}
        for row in Membership.objects.filter(manufacturer=tenant,pk__in=selected).select_related('user').order_by('id')]


def require_admin(member):
    if not administrators(member.manufacturer).filter(pk=member.pk,user=member.user).exists():
        raise PermissionDenied('Active Manufacturer Admin required for journal review. Employee accounting roles remain unconfigured.')


@transaction.atomic
def save_policy(member,values,book_id):
    require_admin(member)
    values=dict(values);reason=values.pop('reason');version=values.pop('version',None)
    book=get_object_or_404(Book.objects.select_for_update(),pk=book_id,manufacturer=member.manufacturer)
    if values['active'] and not book.active:raise ValidationError('Reactivate the book before enabling its review policy.')
    selected=values['reviewer_memberships']
    if values['active'] or selected:
        members=administrators(member.manufacturer) if values['active'] else Membership.objects.filter(manufacturer=member.manufacturer).select_related('user')
        reviewer_selection(members,selected,set(),True)
    elif not isinstance(selected,list):raise ValidationError({'reviewer_memberships':'Provide a list.'})
    values['reviewer_memberships']=sorted(selected)
    policy=ReviewPolicy.objects.select_for_update().filter(book=book,manufacturer=member.manufacturer).first()
    if policy:
        if version is None or policy.version!=version:raise StaleConfiguration()
        if policy.active and not values["active"]:require_manual_reason(reason,"disable this review policy")
        policy.version+=1
    else:
        if version is not None:raise ValidationError('A new policy has no previous version.')
        policy=ReviewPolicy(manufacturer=member.manufacturer,book=book)
    for key,value in values.items():setattr(policy,key,value)
    policy.save()
    ReviewPolicyEvent.objects.create(manufacturer=member.manufacturer,book=book,policy=policy,version=policy.version,
        actor=member.user,reason=audit_remark(reason),snapshot={**policy_snapshot(policy),'reviewers':reviewer_records(member.manufacturer,policy.reviewer_memberships)})
    return policy


def request_fingerprint(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def retry(member,request_id,fingerprint):
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',[f'accounting-review:{member.manufacturer_id}:{request_id}'])
    event=JournalReviewEvent.objects.filter(manufacturer=member.manufacturer,client_request_id=request_id).select_related('review').first()
    if event:
        if event.request_hash!=fingerprint:raise RequestConflict('This review action identifier was already used with different details.')
        return {**event.snapshot,'replayed':True,'latest_version':event.review.version}


def event(member,review,action,reason,request_id,fingerprint):
    saved=review_snapshot(review)
    JournalReviewEvent.objects.create(manufacturer=member.manufacturer,book_id=review.book_id,review=review,
        version=review.version,action=action,actor=member.user,reason=reason,client_request_id=request_id,
        request_hash=fingerprint,snapshot=saved)
    return {**saved,'replayed':False,'latest_version':review.version}


@transaction.atomic
def submit(member,journal_id,values):
    require_admin(member)
    values=dict(values);request_id=values.pop('client_request_id')
    fingerprint=request_fingerprint({'action':'submit','journal_id':journal_id,'actor_id':member.user_id,**values})
    previous=retry(member,request_id,fingerprint)
    if previous:return previous,False
    item=get_object_or_404(Journal,pk=journal_id,manufacturer=member.manufacturer)
    book=get_object_or_404(Book.objects.select_for_update(),pk=item.book_id,manufacturer=member.manufacturer)
    if not book.active:raise ValidationError('Reactivate the book before requesting review.')
    policy=ReviewPolicy.objects.select_for_update().filter(book=book,manufacturer=member.manufacturer,active=True).first()
    if not policy:raise ValidationError('An administrator must explicitly enable a review policy for this book first.')
    year=get_object_or_404(FinancialYear.objects.select_for_update(),pk=item.financial_year_id,manufacturer=member.manufacturer)
    if not year.active or year.closed:raise ValidationError('Choose an open active financial year before requesting review.')
    item=get_object_or_404(Journal.objects.select_for_update(),pk=journal_id,manufacturer=member.manufacturer)
    if item.version!=values['journal_version']:raise StaleConfiguration('The journal changed. Reopen its saved revision before requesting review.')
    if item.financial_year_id!=year.pk:raise StaleConfiguration()
    if item.reviews.filter(status__in=['pending','approved']).exists():raise ValidationError('Withdraw the existing pending or approved review before starting another.')
    source=get_object_or_404(JournalEvent,journal=item,version=item.version,manufacturer=member.manufacturer)
    policy_event=get_object_or_404(ReviewPolicyEvent,policy=policy,version=policy.version,manufacturer=member.manufacturer)
    if item.reviews.filter(journal_version=item.version,policy_event=policy_event).exists():
        raise ValidationError('This saved journal and policy revision were already reviewed. Save a new journal revision or use a revised policy before resubmitting.')
    evidence=list(Evidence.objects.filter(journal=item,journal_version=item.version,withdrawal__isnull=True).order_by('id').values(
        'id','reference','revision','title','sha256','size','uploaded_by_id'))
    contributors=set(item.events.values_list('actor_id',flat=True))|{item.created_by_id,member.user_id}|{row['uploaded_by_id'] for row in evidence}
    reviewers=reviewer_selection(administrators(member.manufacturer),policy.reviewer_memberships,contributors,policy.allow_contributors)
    review=JournalReview.objects.create(manufacturer=member.manufacturer,book=book,journal=item,journal_version=item.version,
        policy_event=policy_event,created_by=member.user,source_snapshot={'journal':source.snapshot,'evidence':evidence,
            'contributors':sorted(contributors),'reviewers':reviewers})
    return event(member,review,'submit',values['reason'],request_id,fingerprint),True


@transaction.atomic
def decide(member,review_id,values):
    require_admin(member)
    values=dict(values);request_id=values.pop('client_request_id')
    fingerprint=request_fingerprint({'review_id':review_id,'actor_id':member.user_id,**values})
    previous=retry(member,request_id,fingerprint)
    if previous:return previous,False
    row=get_object_or_404(JournalReview,pk=review_id,manufacturer=member.manufacturer)
    book=get_object_or_404(Book.objects.select_for_update(),pk=row.book_id,manufacturer=member.manufacturer)
    policy=get_object_or_404(ReviewPolicy.objects.select_for_update(),book=book,manufacturer=member.manufacturer)
    source=get_object_or_404(Journal,pk=row.journal_id,manufacturer=member.manufacturer)
    if values['action']!='withdraw' and not FinancialYear.objects.select_for_update().filter(pk=source.financial_year_id,active=True,closed=False).exists():
        raise ValidationError('Reopen the active financial year before deciding this review.')
    get_object_or_404(Journal.objects.select_for_update(),pk=row.journal_id,manufacturer=member.manufacturer)
    row=get_object_or_404(JournalReview.objects.select_for_update(),pk=review_id,manufacturer=member.manufacturer)
    if row.version!=values['version']:raise StaleConfiguration('This review changed. Refresh before deciding.')
    action=values['action']
    if action=='withdraw':
        if row.status not in ['pending','approved']:raise ValidationError('Only a pending or approved review can be withdrawn.')
        row.status='withdrawn'
    else:
        if row.status!='pending':raise ValidationError('This review is no longer pending.')
        if not book.active or not policy.active or row.policy_event.version!=policy.version:
            raise ValidationError('The active review policy changed. Withdraw and resubmit against the current policy.')
        if not administrators(member.manufacturer).filter(pk=member.pk,user=member.user,pk__in=policy.reviewer_memberships).exists():
            raise ValidationError('An active assigned manufacturer administrator must decide this review.')
        row.status,row.votes=review_decision(policy.mode,row.source_snapshot['reviewers'],row.votes,member.user_id,action)
    row.version+=1;row.save()
    return event(member,row,action,values['reason'],request_id,fingerprint),True


def ensure_editable(journal):
    if journal.reviews.filter(status__in=['pending','approved']).exists():
        raise ValidationError('This journal is frozen for review. Withdraw the pending or approved review before editing its contents or evidence.')
