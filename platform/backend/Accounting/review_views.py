from core.permissions import member_capabilities
from django.db import DatabaseError,IntegrityError
from django.db.models import Q,OuterRef,Subquery
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from core.common import page
from .views import ConfigurationAPI
from .serializers import ConfigurationInput
from .models import Book,Journal,ReviewPolicy,ReviewPolicyEvent,JournalReview,JournalReviewEvent,LedgerEntry
from . import reviews


class PolicyInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    mode=serializers.ChoiceField(choices=['any','all'])
    allow_contributors=serializers.BooleanField()
    reviewer_memberships=serializers.ListField(child=serializers.IntegerField(min_value=1,max_value=9223372036854775807),max_length=20)


class SubmitInput(ConfigurationInput):
    active=None;version=None
    journal_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    client_request_id=serializers.UUIDField()


class DecisionInput(ConfigurationInput):
    active=None
    version=serializers.IntegerField(min_value=0,max_value=2147483646)
    action=serializers.ChoiceField(choices=['approve','reject','withdraw'])
    client_request_id=serializers.UUIDField()


def private(response):
    response['Cache-Control']='private, no-store';return response


class ReviewerChoicesAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,**kwargs):
        member=self.member();rows=reviews.administrators(member.manufacturer)
        search=request.GET.get('search','')
        if len(search)>160:raise ValidationError('Use at most 160 search characters.')
        if search:rows=rows.filter(Q(user__username__icontains=search)|Q(user__first_name__icontains=search)|Q(user__last_name__icontains=search))
        return private(page(request,rows,lambda row:{'id':row.pk,'user_id':row.user_id,'username':row.user.username,
            'name':row.user.get_full_name() or row.user.username}))


class ReviewPoliciesAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']
    def get(self,request,book=None,**kwargs):
        member=self.member();rows=ReviewPolicy.objects.filter(manufacturer=member.manufacturer).select_related('book').order_by('book__code','id')
        if book is not None:
            get_object_or_404(Book,pk=book,manufacturer=member.manufacturer)
            policy=rows.filter(book_id=book).first()
            saved=policy.events.get(version=policy.version).snapshot if policy else None
            return private(Response({**saved,'book_code':policy.book.code} if policy else None))
        return private(page(request,rows,lambda row:{**reviews.policy_snapshot(row),'book_code':row.book.code,'book_name':row.book.name}))

    def post(self,request,book,**kwargs):
        member=self.member();data=PolicyInput(data=request.data);data.is_valid(raise_exception=True)
        try:row=reviews.save_policy(member,dict(data.validated_data),book)
        except (DatabaseError,IntegrityError):raise ValidationError('The policy could not be saved. Refresh its book and review eligible administrator assignments.')
        return private(Response(reviews.policy_snapshot(row)))


class ReviewPolicyHistoryAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,book,**kwargs):
        member=self.member();policy=get_object_or_404(ReviewPolicy,book_id=book,manufacturer=member.manufacturer)
        rows=ReviewPolicyEvent.objects.filter(policy=policy,manufacturer=member.manufacturer).select_related('actor').order_by('-version')
        return private(page(request,rows,lambda row:{'version':row.version,'actor':row.actor.username,'reason':row.reason,'snapshot':row.snapshot,'created_at':row.created_at}))


class ReviewsAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']
    def get(self,request,pk=None,**kwargs):
        member=self.member();rows=JournalReview.objects.filter(manufacturer=member.manufacturer).select_related('journal__financial_year','book','policy_event__policy').order_by('-id')
        rows=rows.annotate(ledger_entry_id=Subquery(LedgerEntry.objects.filter(source_review_id=OuterRef('pk'),reverses__isnull=True).values('id')[:1]))
        def record(row,detail=False):
            current=row.policy_event.policy
            snapshot=reviews.review_snapshot(row)
            if not detail:snapshot.pop('source_snapshot')
            year=row.journal.financial_year
            return {**snapshot,'reference':row.journal.reference,'book_code':row.book.code,'ledger_entry_id':row.ledger_entry_id,
                'policy':row.policy_event.snapshot,'policy_changed':not current.active or current.version!=row.policy_event.version,
                'can_decide':member_capabilities(member,'reviews')['manage'] and row.status=='pending' and row.book.active and year.active and not year.closed and current.active and current.version==row.policy_event.version
                    and any(item['user_id']==member.user_id and item['membership_id']==member.pk for item in row.source_snapshot['reviewers'])
                    and not any(vote['actor']==member.user_id for vote in row.votes)}
        if pk is not None:return private(Response(record(get_object_or_404(rows,pk=pk),True)))
        selected=request.GET.get('journal','')
        if selected:
            if not selected.isascii() or not selected.isdigit() or len(selected)>19 or not 1<=int(selected)<=9223372036854775807:raise ValidationError('Choose a valid saved journal.')
            get_object_or_404(Journal,pk=int(selected),manufacturer=member.manufacturer)
            rows=rows.filter(journal_id=int(selected))
        status=request.GET.get('status','')
        if status:
            if status not in ['pending','approved','rejected','withdrawn']:raise ValidationError('Choose a valid review status.')
            rows=rows.filter(status=status)
        search=request.GET.get('search','')
        if len(search)>160:raise ValidationError('Use at most 160 search characters.')
        if search:rows=rows.filter(journal__reference__icontains=search)
        return private(page(request,rows,record))

    def post(self,request,journal,**kwargs):
        member=self.member();data=SubmitInput(data=request.data);data.is_valid(raise_exception=True)
        try:result,created=reviews.submit(member,journal,dict(data.validated_data))
        except (IntegrityError,DatabaseError):raise ValidationError('Review submission failed. Refresh the saved journal, policy and evidence before trying a new action.')
        return private(Response(result,status=201 if created else 200))


class ReviewActionAPI(ConfigurationAPI):
    http_method_names=['post','options']
    def post(self,request,pk,**kwargs):
        member=self.member();data=DecisionInput(data=request.data);data.is_valid(raise_exception=True)
        try:result,_=reviews.decide(member,pk,dict(data.validated_data))
        except (IntegrityError,DatabaseError):raise ValidationError('The review action could not be recorded. Refresh before trying a new action.')
        return private(Response(result))


class ReviewHistoryAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,pk,**kwargs):
        member=self.member();row=get_object_or_404(JournalReview,pk=pk,manufacturer=member.manufacturer)
        events=JournalReviewEvent.objects.filter(review=row,manufacturer=member.manufacturer).select_related('actor').order_by('-version')
        return private(page(request,events,lambda event:{'action':event.action,'version':event.version,'actor':event.actor.username,
            'reason':event.reason,'created_at':event.created_at,'snapshot':event.snapshot}))
