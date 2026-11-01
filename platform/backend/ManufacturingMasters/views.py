from core.permissions import require_capability
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from core.business_views import membership
from core.common import page
from .models import Item, Party, AuditEvent
from .serializers import ItemInput, PartyInput

REGISTRY = {'items': (Item, ItemInput), 'parties': (Party, PartyInput)}


def serialize(record, input_class):
    return {'id':record.pk, 'active':record.active, 'version':record.version,
            'created_at':record.created_at, 'updated_at':record.updated_at, **input_class(record).data}


class MasterAPI(GenericAPIView):
    def scope(self, writing=False):
        member = membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'masters', writing=writing)
        kind=self.kwargs['kind']
        if kind not in REGISTRY: raise ValidationError({'detail':'Choose items or parties.'})
        model,input_class=REGISTRY[kind]
        return member.manufacturer,model,input_class

    def audit(self,record,input_class,action,reason=''):
        AuditEvent.objects.create(manufacturer=record.manufacturer,actor=self.request.user,
            record_type=self.kwargs['kind'],record_id=record.pk,action=action,reason=reason,
            snapshot={'id':record.pk,'version':record.version,'active':record.active,**input_class(record).data})

    def get(self,request,*args,**kwargs):
        tenant,model,input_class=self.scope()
        qs=model.objects.filter(manufacturer=tenant).order_by('name','id')
        if 'pk' in kwargs: return Response(serialize(get_object_or_404(qs,pk=kwargs['pk']),input_class))
        query=request.GET.get('search','').strip()
        if len(query)>200: raise ValidationError({'search':'Use at most 200 characters.'})
        if query: qs=qs.filter(Q(code__icontains=query)|Q(name__icontains=query))
        active=request.GET.get('active','true')
        if active not in ['true','false','all']: raise ValidationError({'active':'Choose true, false or all.'})
        if active!='all': qs=qs.filter(active=active=='true')
        category=request.GET.get('category','')
        if category:
            if model is Party: qs=qs.filter(kind__in=[category,'both'])
            else: qs=qs.filter(item_type=category)
        purpose=request.GET.get('purpose','')
        if model is Item and purpose=='manufacture': qs=qs.filter(item_type__in=['made','subassembly','finished'],supply_route__in=['make','mixed'])
        elif model is Item and purpose=='component': qs=qs.exclude(item_type='service')
        elif model is Item and purpose=='purchase': qs=qs.filter(supply_route__in=['buy','mixed'])
        return page(request,qs,lambda record:serialize(record,input_class))

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        if 'pk' in kwargs: raise ValidationError({'detail':'Use PATCH to update an existing record.'})
        tenant,model,input_class=self.scope(writing=True)
        data=input_class(data=request.data,context={'tenant':tenant}); data.is_valid(raise_exception=True)
        try:
            with transaction.atomic(): record=data.save(manufacturer=tenant)
        except IntegrityError: raise ValidationError({'code':'This code already exists. Reload and choose another.'})
        self.audit(record,input_class,'created')
        return Response(serialize(record,input_class),status=201)

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        if 'pk' not in kwargs: raise ValidationError({'detail':'Choose an existing record to update.'})
        tenant,model,input_class=self.scope(writing=True)
        record=get_object_or_404(model.objects.select_for_update(),manufacturer=tenant,pk=kwargs['pk'])
        if type(request.data.get('version')) is not int or request.data['version'] != record.version:
            return Response({'detail':'This record changed. Reload before saving.'},status=409)
        values=dict(request.data); values.pop('version',None)
        if 'active' in values:
            if set(values)-{'active','reason'}: raise ValidationError({'detail':'Change record status separately from its details.'})
            if type(values['active']) is not bool: raise ValidationError({'active':'Use true or false.'})
            reason=serializers.CharField(max_length=1000).run_validation(values.get('reason',''))
            if values['active']==record.active: raise ValidationError({'active':'The record already has that status.'})
            record.active=values['active'];record.version+=1;record.save()
            self.audit(record,input_class,'reactivated' if record.active else 'deactivated',reason)
        else:
            if not record.active: raise ValidationError({'detail':'Reactivate this record before editing.'})
            if not values: raise ValidationError({'detail':'Provide at least one change.'})
            data=input_class(record,data=values,partial=True,context={'tenant':tenant});data.is_valid(raise_exception=True)
            record=data.save(version=record.version+1)
            self.audit(record,input_class,'updated')
        return Response(serialize(record,input_class))


class HistoryAPI(MasterAPI):
    def get(self,request,*args,**kwargs):
        tenant,model,input_class=self.scope()
        get_object_or_404(model,manufacturer=tenant,pk=kwargs['pk'])
        events=AuditEvent.objects.filter(manufacturer=tenant,record_type=kwargs['kind'],record_id=kwargs['pk']).select_related('actor').order_by('-id')
        return page(request,events,lambda event:{'id':event.pk,'action':event.action,'reason':event.reason,
            'actor':event.actor.username,'created_at':event.created_at,'snapshot':event.snapshot})

    def post(self,*args,**kwargs): raise PermissionDenied('History is read-only.')
    def patch(self,*args,**kwargs): raise PermissionDenied('History is read-only.')
