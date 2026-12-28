from core.permissions import require_capability
import hashlib,json,uuid
from decimal import Decimal
from django.db import transaction
from django.db.models import Q,F
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError
from core.business_views import membership
from core.common import page
from core.uploads import stored_private_document
from Commercial.models import Document,Line
from ManufacturingEngineering.models import Package
from ManufacturingProduction.models import OutputReport
from ManufacturingSupply.models import Balance
from .models import Pack,PackLine,Attachment
from .serializers import PackInput,ActionInput
from . import services


def record(pack,detail=False):
    result=services.snapshot(pack)
    result.update(order_reference=pack.order.reference,customer=pack.order.customer_name,created_at=pack.created_at)
    if detail:
        result['lines']=[{'id':line.pk,'order_line':line.order_line_id,'order_position':line.order_line.position,'order_description':line.order_line.description,'fulfilment_route':line.order_line.fulfilment_route,
            'output':line.output_id,'job_reference':line.output.job.reference if line.output_id else 'Purchased stock','job_id':line.output.job_id if line.output_id else None,'balance':line.balance_id,
            'location':line.balance.location.code,'lot':line.balance.lot,'item_snapshot':line.item_snapshot,
            'quantity':str(line.quantity),'held_quantity':str(line.held_quantity)} for line in pack.lines.select_related('order_line','output__job','balance__location')]
        result['attachments']=list(pack.attachments.order_by('id').values('id','original_name','size','created_at'))
    else:result.pop('lines',None)
    return result


class TenantAPI(GenericAPIView):
    permission_module = 'fulfilment'
    def tenant(self,writing=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, self.permission_module, writing=writing)
        if writing:services.stock.lock_tenant(member.manufacturer)
        return member.manufacturer
    def pack(self,locked=False):
        tenant=self.tenant(writing=locked)
        return get_object_or_404(Pack.objects.select_for_update() if locked else Pack.objects.all(),manufacturer=tenant,pk=self.kwargs['pk'])
    def stale(self,pack):
        if type(self.request.data.get('version')) is not int or self.request.data['version']!=pack.version:
            return Response({'detail':'This package changed. Reload before continuing.'},status=409)


class PacksAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        qs=Pack.objects.filter(manufacturer=self.tenant()).select_related('order').order_by('-id')
        if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
        if request.GET.get('order'):
            if not request.GET['order'].isdigit():raise ValidationError({'order':'Choose an order ID.'})
            qs=qs.filter(order_id=request.GET['order'])
        search=request.GET.get('search','').strip()
        if search:qs=qs.filter(Q(reference__icontains=search)|Q(order__reference__icontains=search)|Q(order__customer_name__icontains=search)|Q(marks__icontains=search))
        return page(request,qs,record)
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True);values=dict(request.data)
        key=serializers.UUIDField().run_validation(values.pop('client_request_id',str(uuid.uuid4())))
        digest=hashlib.sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()
        previous=Pack.objects.filter(manufacturer=tenant,client_request_id=key).first()
        if previous:
            if previous.request_hash!=digest:raise ValidationError({'client_request_id':'Request ID was already used for different package contents.'})
            return Response(record(previous,True))
        data=PackInput(data=values,context={'tenant':tenant});data.is_valid(raise_exception=True)
        pack=services.create(tenant,request.user,dict(data.validated_data),key,digest)
        return Response(record(pack,True),status=201)


class PackAPI(TenantAPI):
    def get(self,request,*args,**kwargs):return Response(record(self.pack(),True))
    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        pack=self.pack(locked=True);stale=self.stale(pack)
        if stale is not None:return stale
        data=PackInput(pack,data={k:v for k,v in request.data.items() if k!='version'},partial=True,context={'tenant':pack.manufacturer});data.is_valid(raise_exception=True)
        return Response(record(services.edit(pack,request.user,dict(data.validated_data)),True))


class ActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        pack=self.pack(locked=True)
        data=ActionInput(data={k:v for k,v in request.data.items() if k!='version'});data.is_valid(raise_exception=True)
        if data.validated_data['action']=='approve_pack' and pack.status=='packed':return Response(record(pack,True))
        stale=self.stale(pack)
        if stale is not None:return stale
        return Response(record(services.action(pack,request.user,**data.validated_data),True))


class PlanningAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();kind=request.GET.get('kind','orders');search=request.GET.get('search','').strip()
        if kind=='orders':
            qs=Document.objects.filter(manufacturer=tenant,kind='sales_order',status='confirmed').order_by('-id')
            if search:qs=qs.filter(Q(reference__icontains=search)|Q(customer_name__icontains=search))
            return page(request,qs,lambda order:{'id':order.pk,'reference':order.reference,'customer':order.customer_name,'shipping_address':order.shipping_address})
        def identifier(name):
            value=request.GET.get(name,'')
            if not value.isdigit():raise ValidationError({name:'Choose a valid ID.'})
            return int(value)
        if kind=='order_lines':
            order=get_object_or_404(Document,manufacturer=tenant,kind='sales_order',status='confirmed',pk=identifier('order'))
            qs=order.items.exclude(fulfilment_route='service').order_by('position')
            if search:qs=qs.filter(description__icontains=search)
            return page(request,qs,lambda line:{'id':line.pk,'position':line.position,'description':line.description,'unit':line.unit,'fulfilment_route':line.fulfilment_route,'item_id':line.item_id,'item_snapshot':services.item_snapshot(line.item) if line.item_id else None,'quantity':str(line.quantity),'unassigned':str(max(Decimal('0'),line.quantity-services.committed(line.packed_lines.all())))})
        if kind=='outputs':
            line=get_object_or_404(Line,manufacturer=tenant,document__kind='sales_order',document__status='confirmed',pk=identifier('order_line'))
            items=Package.objects.filter(manufacturer=tenant,order_line=line,status='released').values_list('output_item_id',flat=True)
            qs=OutputReport.objects.filter(manufacturer=tenant,status='posted',accepted_quantity__gt=0,job__parent_material__isnull=True,job__output_item_id__in=items).filter(Q(job__order_line=line)|Q(job__order_line__isnull=True)).select_related('job__output_item').order_by('-id')
            if search:qs=qs.filter(Q(job__reference__icontains=search)|Q(lot__icontains=search)|Q(job__output_item__code__icontains=search))
            return page(request,qs,lambda report:{'id':report.pk,'job':report.job.reference,'job_id':report.job_id,'item':report.job.output_item_id,'item_snapshot':services.item_snapshot(report.job.output_item),
                'lot':report.lot,'accepted':str(report.accepted_quantity),'unassigned':str(max(Decimal('0'),report.accepted_quantity-services.committed(report.packed_lines.all(),for_output=True)))})
        if kind=='balances':
            if request.GET.get('order_line'):
                line=get_object_or_404(Line,manufacturer=tenant,document__kind='sales_order',document__status='confirmed',fulfilment_route='purchased',pk=identifier('order_line'))
                qs=Balance.objects.filter(manufacturer=tenant,item_id=line.item_id,quantity__gt=F('reserved'),location__active=True,item__active=True).select_related('location').order_by('id')
                return page(request,qs,lambda balance:{'id':balance.pk,'location':balance.location.code,'lot':balance.lot,'available':str(balance.quantity-balance.reserved)})
            output=get_object_or_404(OutputReport,manufacturer=tenant,status='posted',accepted_quantity__gt=0,pk=identifier('output'))
            qs=Balance.objects.filter(manufacturer=tenant,item_id=output.job.output_item_id,lot=output.lot,quantity__gt=F('reserved'),location__active=True,item__active=True).select_related('location').order_by('location__code','id')
            if search:qs=qs.filter(Q(location__code__icontains=search)|Q(location__name__icontains=search))
            return page(request,qs,lambda balance:{'id':balance.pk,'location':balance.location.code,'lot':balance.lot,'available':str(balance.quantity-balance.reserved)})
        raise ValidationError({'kind':'Choose orders, order_lines, outputs or balances.'})


class HistoryAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        pack=self.pack()
        return page(request,pack.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'reason':event.reason,'actor':event.actor.username,'snapshot':event.snapshot,'created_at':event.created_at})


class AttachmentAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        pack=self.pack(locked=True)
        if pack.status=='cancelled':raise ValidationError({'status':'Cancelled packages do not accept evidence.'})
        if pack.attachments.count()>=20:raise ValidationError({'file':'At most 20 evidence files per package.'})
        attachment=Attachment.objects.create(manufacturer=pack.manufacturer,pack=pack,uploaded_by=request.user,**stored_private_document(request.FILES.get('file'),'fulfilment_attachments'))
        services.changed(pack,request.user,'attachment_added',attachment.original_name)
        return Response(record(pack,True),status=201)
    def get(self,request,*args,**kwargs):
        pack=self.pack();attachment=get_object_or_404(Attachment,manufacturer=pack.manufacturer,pack=pack,pk=kwargs['attachment'])
        response=FileResponse(attachment.file.open('rb'),as_attachment=True,filename=attachment.original_name,content_type=attachment.content_type)
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff';return response
