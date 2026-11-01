"""Manufacturer-admin read-only ledger and trial balance; no posting endpoints."""
from decimal import Decimal
from django.db import connection
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from core.common import page
from .views import ConfigurationAPI
from .models import Book,Account,LedgerEntry,PostingPolicy
from .validation import accounting_date
from . import ledger_queries


def filters(request,kind):
    allowed={'book','date_from','date_to','page','page_size'}
    if kind in ['entries','trial-balance']:allowed.add('search')
    if kind=='trial-balance':allowed.add('include_zero')
    if kind=='statement':allowed.add('account')
    if set(request.GET)-allowed:raise ValidationError('This report received an unsupported filter.')
    if any(len(values)!=1 for _,values in request.GET.lists()):raise ValidationError('Provide each report filter only once.')
    fields={'book':serializers.IntegerField(min_value=1,max_value=9223372036854775807),
        'date_from':serializers.CharField(max_length=10),'date_to':serializers.CharField(max_length=10),
        'page':serializers.RegexField(r'^[1-9][0-9]{0,8}$',default='1'),
        'page_size':serializers.ChoiceField(choices=['10','25','50'],default='10')}
    if 'search' in allowed:fields['search']=serializers.CharField(max_length=160,allow_blank=True,default='')
    if kind=='statement':fields['account']=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    if kind=='trial-balance':fields['include_zero']=serializers.ChoiceField(choices=['0','1'],default='0')
    serializer=serializers.Serializer(data=request.GET)
    serializer.fields.update(fields);serializer.is_valid(raise_exception=True)
    values=dict(serializer.validated_data)
    for key in ['date_from','date_to']:values[key]=accounting_date(values[key],key)
    if values['date_from']>values['date_to']:raise ValidationError({'date_to':'End date must be on or after the start date.'})
    values['page']=int(values['page']);values['page_size']=int(values['page_size'])
    return values


def normalized(value):
    if isinstance(value,Decimal):return format(value,'.2f')
    if isinstance(value,dict):return {key:normalized(item) for key,item in value.items()}
    if isinstance(value,list):return [normalized(item) for item in value]
    return value


def private(data):
    response=Response(normalized(data));response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff'
    return response


def entry_data(entry,detail=False):
    reversal=getattr(entry,'reversal',None)
    data={key:getattr(entry,key) for key in ['id','book_id','financial_year_id','source_review_id','source_review_version',
        'entry_date','reference','narration','currency','debit_total','credit_total','reverses_id','created_at','actor_id','reason','posting_policy_event_id']}
    data.update(kind='reversal' if entry.reverses_id else 'original',reversal_id=reversal.pk if reversal else None,
        reversal_date=reversal.entry_date if reversal else None)
    if detail:
        review=entry.review_snapshot;source=review['source_snapshot']['journal']
        data.update(book_code=entry.book.code,book_name=entry.book.name,actor=entry.actor.username,
            source_journal={'id':source['id'],'version':source['version'],'reference':source['reference']},
            approval={'version':review['version'],'votes':review['votes'],'reviewers':review['source_snapshot']['reviewers']},
            master_and_actor_labels_are_current=True)
        data['posting_authority']=entry.posting_policy_event.snapshot if entry.posting_policy_event_id else None
    return data


class LedgerReportAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,kind,**kwargs):
        member=self.member()
        if connection.vendor!='postgresql':raise ValidationError('Financial ledger reporting requires PostgreSQL.')
        values=filters(request,kind);book=get_object_or_404(Book,pk=values['book'],manufacturer=member.manufacturer)
        common=[member.manufacturer_id,book.pk]
        tail=[values['page'],values['page_size']]
        start,end=values['date_from'],values['date_to']
        account=None
        if kind=='entries':result=ledger_queries.entries(*common,start,end,values['search'],*tail)
        elif kind=='statement':
            account=get_object_or_404(Account,pk=values['account'],book=book,manufacturer=member.manufacturer)
            result=ledger_queries.statement(*common,account.pk,start,end,*tail)
        else:result=ledger_queries.trial_balance(*common,start,end,values['search'],values['include_zero']=='1',*tail)
        totals=result['totals']
        if kind=='trial-balance':totals['balanced']=all(totals[left]==totals[right] for left,right in [
            ('opening_debit','opening_credit'),('debit','credit'),('closing_debit','closing_credit')])
        scope={'kind':kind,'book':{'id':book.pk,'code':book.code,'name':book.name,'currency':book.currency},
            'date_from':start,'date_to':end,'basis':'retained_ledger_only','totals_ignore_search':True,
            'labels_are_current':kind=='trial-balance',
            'posting_enabled':PostingPolicy.objects.filter(book=book,manufacturer=member.manufacturer,active=True).exists()}
        if account:scope['account']={'id':account.pk,'code':account.code,'name':account.name,'active':account.active}
        return private({**result,'scope':scope})


class LedgerEntryAPI(ConfigurationAPI):
    http_method_names=['get','head','options']
    def get(self,request,pk,**kwargs):
        member=self.member()
        if set(request.GET)-{'page','page_size'} or any(len(v)!=1 for _,v in request.GET.lists()):
            raise ValidationError('Only one page and page size may be supplied for saved entry lines.')
        entry=get_object_or_404(LedgerEntry.objects.select_related('book','actor','reversal'),pk=pk,manufacturer=member.manufacturer)
        lines=page(request,entry.lines.order_by('position'),lambda line:{key:getattr(line,key) for key in [
            'position','account_id','account_code','account_name','account_type','description','debit','credit']}).data
        return private({'entry':entry_data(entry,True),'lines':lines})
