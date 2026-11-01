from django.db import transaction,IntegrityError,DatabaseError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from core.common import page
from .views import ConfigurationAPI
from .models import Journal,JournalEvent,FinancialYear
from .journal_serializers import JournalInput
from .validation import accounting_date
from . import journals
from core.branding import profile_data


class JournalsAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']

    def get(self,request,**kwargs):
        member=self.member();rows=journals.with_posting(Journal.objects.filter(manufacturer=member.manufacturer).select_related('book','financial_year')).order_by('-id')
        for parameter,field in [('book','book_id'),('year','financial_year_id')]:
            value=request.GET.get(parameter,'')
            if value:
                if len(value)>19 or not value.isascii() or not value.isdigit() or not 1<=int(value)<=9223372036854775807:raise ValidationError({parameter:'Choose a valid record.'})
                rows=rows.filter(**{field:int(value)})
        start=request.GET.get('date_from','');end=request.GET.get('date_to','')
        if start:start=accounting_date(start,'date_from');rows=rows.filter(entry_date__gte=start)
        if end:end=accounting_date(end,'date_to');rows=rows.filter(entry_date__lte=end)
        if start and end and start>end:raise ValidationError({'date_to':'End date must be on or after the start date.'})
        search=request.GET.get('search','')
        if len(search)>160:raise ValidationError({'search':'Use at most 160 characters.'})
        if search:rows=rows.filter(Q(reference__icontains=search)|Q(narration__icontains=search))
        return page(request,rows,journals.summary)

    def save_journal(self,request,pk=None):
        member=self.member();serializer=JournalInput(data=request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():result,created=journals.save(member,dict(serializer.validated_data),pk)
        except IntegrityError:return Response({'detail':'A duplicate reference or database constraint prevented this save. Refresh and check the journal.'},status=409)
        except DatabaseError as error:
            if getattr(error.__cause__,'pgcode',None)!='P0001':raise
            return Response({'detail':'Journal details failed a database guard. Refresh and check the year, accounts and balanced lines.'},status=409)
        return Response(result,status=201 if pk is None and created else 200)

    def post(self,request,**kwargs):return self.save_journal(request)


class JournalAPI(JournalsAPI):
    http_method_names=['get','patch','head','options']

    def get(self,request,pk,**kwargs):
        member=self.member();journal=get_object_or_404(journals.with_posting(Journal.objects.select_related('book','financial_year')),pk=pk,manufacturer=member.manufacturer)
        review=journal.reviews.filter(status__in=['pending','approved']).order_by('-id').values('id','status','journal_version').first()
        return Response({**journals.snapshot(journal),'book_code':journal.book.code,'book_name':journal.book.name,
            'year_label':f'{journal.financial_year.starts_on} → {journal.financial_year.ends_on}','review_lock':review,
            'ledger_entry_id':journal.ledger_entry_id,'ledger_reversal_id':journal.ledger_reversal_id})

    def patch(self,request,pk,**kwargs):return self.save_journal(request,pk)


class JournalHistoryAPI(JournalAPI):
    http_method_names=['get','head','options']

    def get(self,request,pk,**kwargs):
        member=self.member();journal=get_object_or_404(Journal,pk=pk,manufacturer=member.manufacturer)
        return page(request,journal.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'version':event.version,
            'actor':event.actor.get_full_name() or event.actor.username,'reason':event.reason,'snapshot':event.snapshot,'created_at':event.created_at.isoformat()})


class JournalRevisionAPI(JournalAPI):
    http_method_names=['get','head','options']

    def get(self,request,pk,version,**kwargs):
        member=self.member()
        event=get_object_or_404(JournalEvent.objects.select_related('actor','journal__book'),journal_id=pk,version=version,manufacturer=member.manufacturer)
        saved=event.snapshot
        year=get_object_or_404(FinancialYear,pk=saved['financial_year_id'],manufacturer=member.manufacturer,book_id=saved['book_id'])
        response=Response({'snapshot':saved,'recorded_by':event.actor.get_full_name() or event.actor.username,'actor_id':event.actor_id,
            'recorded_at':event.created_at.isoformat(),'reason':event.reason,'current_version':event.journal.version,
            'book':{'id':event.journal.book_id,'code':event.journal.book.code,'name':event.journal.book.name},
            'financial_year':{'starts_on':year.starts_on.isoformat(),'ends_on':year.ends_on.isoformat()},
            'manufacturer':profile_data(member.manufacturer),'display_profiles_are_current':True})
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff'
        return response
