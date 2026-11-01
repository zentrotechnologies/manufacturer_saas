from core.permissions import member_capabilities
from django.db import DatabaseError,IntegrityError
from django.db.models import Q,Exists,OuterRef
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from core.common import page
from .views import ConfigurationAPI
from .serializers import ConfigurationInput
from .ledger_views import private,entry_data
from .models import Book,PostingPolicy,PostingPolicyEvent,JournalReview,LedgerEntry,Account
from . import posting
from .validation import accounting_date


class PostingPolicyInput(ConfigurationInput):
    posting_memberships=serializers.ListField(child=serializers.IntegerField(min_value=1,max_value=9223372036854775807),max_length=20)
    reversal_memberships=serializers.ListField(child=serializers.IntegerField(min_value=1,max_value=9223372036854775807),max_length=20)
    allow_contributors=serializers.BooleanField()
    allow_reviewers=serializers.BooleanField()
    allow_original_poster_reverse=serializers.BooleanField()


class PostInput(ConfigurationInput):
    active=None;version=None
    review_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    policy_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    client_request_id=serializers.UUIDField()


class ReverseInput(ConfigurationInput):
    active=None;version=None
    policy_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    financial_year_id=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    entry_date=serializers.CharField(max_length=10)
    reference=serializers.CharField(min_length=3,max_length=80)
    narration=serializers.CharField(min_length=10,max_length=4000)
    client_request_id=serializers.UUIDField()
    def validate_entry_date(self,value):return accounting_date(value,'entry_date')


def policy_record(policy):
    return policy.events.get(version=policy.version).snapshot if policy else None


def account_reasons(manufacturer,book,lines):
    ids={line['account_id'] for line in lines}
    count=Account.objects.filter(manufacturer=manufacturer,book_id=book,pk__in=ids,active=True,posting_allowed=True).count()
    return [] if count==len(ids) else ['A retained account is inactive or no longer allows posting.']


class PostingPolicyAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']
    def get(self,request,book,**kwargs):
        member=self.member();get_object_or_404(Book,pk=book,manufacturer=member.manufacturer)
        policy=PostingPolicy.objects.filter(book_id=book,manufacturer=member.manufacturer).first()
        return private(policy_record(policy))
    def post(self,request,book,**kwargs):
        member=self.member();data=PostingPolicyInput(data=request.data);data.is_valid(raise_exception=True)
        try:policy=posting.save_policy(member,dict(data.validated_data),book)
        except IntegrityError:return Response({'detail':'Posting authority conflicts with a newer or duplicate policy. Refresh before saving.'},status=409)
        except DatabaseError:raise ValidationError('Posting authority was not saved. Check the current book and active administrator assignments.')
        return private(policy_record(policy))


class PostingHistoryAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,book,**kwargs):
        member=self.member();policy=get_object_or_404(PostingPolicy,book_id=book,manufacturer=member.manufacturer)
        rows=PostingPolicyEvent.objects.filter(policy=policy,manufacturer=member.manufacturer).select_related('actor').order_by('-version')
        return private(page(request,rows,lambda event:{'version':event.version,'actor':event.actor.username,
            'reason':event.reason,'snapshot':event.snapshot,'created_at':event.created_at}).data)


class PostingReviewsAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,pk=None,**kwargs):
        member=self.member()
        rows=JournalReview.objects.filter(manufacturer=member.manufacturer).select_related('book','journal__financial_year','policy_event__policy')
        if pk is not None:
            review=get_object_or_404(rows,pk=pk)
            policy=PostingPolicy.objects.filter(book=review.book,manufacturer=member.manufacturer).first()
            frozen=posting.review_snapshot(review);reasons=posting.authority_reasons(member,policy,frozen)
            if not member_capabilities(member,'posting')['manage']:reasons.append('Your role has view-only posting access.')
            existing=LedgerEntry.objects.filter(source_review=review,reverses__isnull=True).first()
            year=review.journal.financial_year
            if review.status!='approved':reasons.append('The saved source review must be approved.')
            if review.journal.version!=review.journal_version:reasons.append('The journal revision no longer matches this review.')
            if not review.book.active:reasons.append('Reactivate the source accounting book.')
            if not year.active or year.closed:reasons.append('The source financial year must be active and open.')
            if not review.policy_event.policy.active or review.policy_event.policy.version!=review.policy_event.version:reasons.append('The review approval policy changed. Resolve the source review first.')
            if existing:reasons.append('A retained ledger entry already exists for this review.')
            reasons+=account_reasons(member.manufacturer,review.book_id,review.source_snapshot['journal']['lines'])
            return private({'review':frozen,'book_code':review.book.code,'book_name':review.book.name,
                'policy_version':policy.version if policy else None,'can_post':not reasons,'reasons':reasons,
                'existing_entry_id':existing.pk if existing else None})
        if set(request.GET)-{'book','search','page','page_size'} or any(len(v)!=1 for _,v in request.GET.lists()):raise ValidationError('Use one supported posting-queue filter at a time.')
        book=serializers.IntegerField(min_value=1,max_value=9223372036854775807).run_validation(request.GET.get('book'))
        get_object_or_404(Book,pk=book,manufacturer=member.manufacturer)
        search=request.GET.get('search','')
        if len(search)>160:raise ValidationError('Use at most160 search characters.')
        posted=LedgerEntry.objects.filter(source_review_id=OuterRef('pk'),reverses__isnull=True)
        rows=rows.filter(book_id=book,status='approved').annotate(has_entry=Exists(posted)).filter(has_entry=False).order_by('-id')
        if search:rows=rows.filter(Q(journal__reference__icontains=search)|Q(journal__narration__icontains=search))
        return private(page(request,rows,lambda row:{'id':row.pk,'version':row.version,'reference':row.source_snapshot['journal']['reference'],
            'entry_date':row.source_snapshot['journal']['entry_date'],'journal_version':row.journal_version}).data)


class PostReviewAPI(ConfigurationAPI):
    http_method_names=['post','options']
    def post(self,request,pk,**kwargs):
        member=self.member();data=PostInput(data=request.data);data.is_valid(raise_exception=True)
        try:entry,created=posting.post_review(member,pk,dict(data.validated_data))
        except IntegrityError:return Response({'detail':'A ledger entry or reference already exists. Refresh before starting another posting action.'},status=409)
        except DatabaseError:raise ValidationError('Posting was not recorded. Check the current approval, authority, accounts and open financial year.')
        return private({'entry':entry_data(entry),'replayed':not created})


class ReverseEntryAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']
    def get(self,request,pk,**kwargs):
        member=self.member();entry=get_object_or_404(LedgerEntry.objects.select_related('book','actor','reversal'),pk=pk,manufacturer=member.manufacturer)
        policy=PostingPolicy.objects.filter(book=entry.book,manufacturer=member.manufacturer).first()
        reasons=posting.authority_reasons(member,policy,entry.review_snapshot,entry)
        if not member_capabilities(member,'posting')['manage']:reasons.append('Your role has view-only posting access.')
        if entry.reverses_id:reasons.append('Reverse only an original entry, never a reversal.')
        if getattr(entry,'reversal',None):reasons.append('This original already has a retained reversal.')
        if not entry.book.active:reasons.append('Reactivate the source accounting book before reversing.')
        reasons+=account_reasons(member.manufacturer,entry.book_id,entry.review_snapshot['source_snapshot']['journal']['lines'])
        return private({'entry':entry_data(entry,True),'policy_version':policy.version if policy else None,
            'can_reverse':not reasons,'reasons':reasons})
    def post(self,request,pk,**kwargs):
        member=self.member();data=ReverseInput(data=request.data);data.is_valid(raise_exception=True)
        try:entry,created=posting.reverse_entry(member,pk,dict(data.validated_data))
        except IntegrityError:return Response({'detail':'This source was already reversed or its book reference is in use. Refresh the original.'},status=409)
        except DatabaseError:raise ValidationError('The reversal was not recorded. Check current authority, retained source and the target open year.')
        return private({'entry':entry_data(entry),'replayed':not created})
