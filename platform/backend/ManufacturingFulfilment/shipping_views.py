import hashlib,json,uuid
from django.db import transaction
from django.db.models import Q,F,Sum
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from core.common import page
from core.uploads import stored_private_document
from .views import TenantAPI
from .models import (Shipment,Pack,ShipmentAttachment,TransitEvent,DeliveryReceipt,DeliveryLine,ReturnReceipt,TransitLoss)
from .shipping_serializers import ShipmentInput,ShipmentActionInput,TransitInput,DeliveryInput,ReturnInput,LossInput
from . import shipping_services as services


def record(shipment,detail=False):
    if not detail:return {'id':shipment.pk,'reference':shipment.reference,'status':shipment.status,'version':shipment.version,'order':shipment.order_id,
        'order_reference':shipment.order.reference,'customer':shipment.order.customer_name,'carrier_name':shipment.carrier_name,
        'planned_dispatch':shipment.planned_dispatch,'expected_delivery':shipment.expected_delivery,'tracking_reference':shipment.tracking_reference,'package_count':shipment.packages.count()}
    result=services.snapshot(shipment)
    result.update(order_reference=shipment.order.reference,customer=shipment.order.customer_name)
    result['packages']=[{'id':pack.pk,'reference':pack.reference,'status':pack.status,'gross_weight':str(pack.gross_weight),'marks':pack.marks,'seal_number':pack.seal_number} for pack in shipment.packages.order_by('id')]
    result['lines']=[{'id':line.pk,'pack_id':line.pack_id,'pack_reference':line.pack.reference,'item':line.item_snapshot,'order_line':line.order_line_id,
        'order_position':line.order_line.position,'job_reference':line.output.job.reference if line.output_id else 'Purchased stock','lot':line.balance.lot,'quantity':str(line.quantity),
        **{key:str(value) for key,value in services.line_state(line).items()}} for line in services.lines(shipment).order_by('id')]
    result['attachments']=list(shipment.attachments.order_by('id').values('id','kind','original_name','size','created_at'))
    return result


def delivery_record(receipt):
    return {'id':receipt.pk,'occurred_at':receipt.occurred_at,'recipient_name':receipt.recipient_name,'recipient_phone':receipt.recipient_phone,'receipt_reference':receipt.receipt_reference,
        'notes':receipt.notes,'proof':receipt.proof_id,'actor':receipt.actor.username,
        'lines':[{'id':line.pk,'pack_line':line.pack_line_id,'accepted':str(line.accepted_quantity),'damaged':str(line.damaged_quantity),'refused':str(line.refused_quantity),
            'notes':line.notes,'return_pending':str(line.damaged_quantity+line.refused_quantity-services.total(line.returns.all(),'accepted_quantity')-services.total(line.returns.all(),'scrap_quantity'))} for line in receipt.lines.all()]}


class ShipmentAPIBase(TenantAPI):
    permission_module = 'shipments'
    def shipment(self,locked=False):
        tenant=self.tenant(writing=locked)
        return get_object_or_404(Shipment.objects.select_for_update() if locked else Shipment.objects.all(),manufacturer=tenant,pk=self.kwargs['pk'])
    def stale(self,shipment):
        if type(self.request.data.get('version')) is not int or self.request.data['version']!=shipment.version:return Response({'detail':'This shipment changed. Reload before continuing.'},status=409)
    def body(self):return {k:v for k,v in self.request.data.items() if k not in ['version','client_request_id']}
    def replay(self,model,shipment):
        key=serializers.UUIDField().run_validation(self.request.data.get('client_request_id',str(uuid.uuid4())))
        digest=hashlib.sha256(json.dumps({'shipment':shipment.pk,'body':self.body()},sort_keys=True,default=str).encode()).hexdigest()
        previous=model.objects.filter(manufacturer=shipment.manufacturer,client_request_id=key).first()
        if previous and previous.request_hash!=digest:raise ValidationError({'client_request_id':'This retry identifier belongs to a different shipment action.'})
        return key,digest,previous


class ShipmentsAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        qs=Shipment.objects.filter(manufacturer=self.tenant()).select_related('order').order_by('-id')
        if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(order__reference__icontains=query)|Q(order__customer_name__icontains=query)|Q(carrier_name__icontains=query)|Q(tracking_reference__icontains=query))
        return page(request,qs,record)
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True);values=dict(request.data)
        key=serializers.UUIDField().run_validation(values.pop('client_request_id',str(uuid.uuid4())))
        digest=hashlib.sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()
        previous=Shipment.objects.filter(manufacturer=tenant,client_request_id=key).first()
        if previous:
            if previous.request_hash!=digest:raise ValidationError({'client_request_id':'This identifier was used for a different shipment plan.'})
            return Response(record(previous,True))
        data=ShipmentInput(data=values,context={'tenant':tenant});data.is_valid(raise_exception=True)
        return Response(record(services.create(tenant,request.user,dict(data.validated_data),key,digest),True),status=201)


class ShipmentAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):return Response(record(self.shipment(),True))
    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True);stale=self.stale(shipment)
        if stale is not None:return stale
        data=ShipmentInput(shipment,data={k:v for k,v in request.data.items() if k!='version'},partial=True,context={'tenant':shipment.manufacturer});data.is_valid(raise_exception=True)
        return Response(record(services.edit(shipment,request.user,dict(data.validated_data)),True))


class ShipmentActionAPI(ShipmentAPIBase):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True)
        data=ShipmentActionInput(data={k:v for k,v in request.data.items() if k!='version'});data.is_valid(raise_exception=True)
        if data.validated_data['action']=='dispatch' and shipment.dispatched_at:return Response(record(shipment,True))
        stale=self.stale(shipment)
        if stale is not None:return stale
        return Response(record(services.action(shipment,request.user,**data.validated_data),True))


class ShippingPlanningAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();order=request.GET.get('order','')
        if not order.isdigit():raise ValidationError({'order':'Choose a confirmed sales order first.'})
        qs=Pack.objects.filter(manufacturer=tenant,order_id=order,status='packed',shipment__isnull=True).order_by('id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(marks__icontains=query)|Q(seal_number__icontains=query))
        return page(request,qs,lambda pack:{'id':pack.pk,'reference':pack.reference,'marks':pack.marks,'seal_number':pack.seal_number,'gross_weight':str(pack.gross_weight)})


class TransitAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        return page(request,shipment.transit_events.select_related('actor').order_by('-occurred_at','-id'),lambda event:{'id':event.pk,'kind':event.kind,'occurred_at':event.occurred_at,'location':event.location,'reference':event.reference,'notes':event.notes,'actor':event.actor.username})
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True);key,digest,previous=self.replay(TransitEvent,shipment)
        if previous:return Response(record(shipment,True))
        stale=self.stale(shipment)
        if stale is not None:return stale
        data=TransitInput(data=self.body());data.is_valid(raise_exception=True)
        services.transit(shipment,request.user,dict(data.validated_data),key,digest);return Response(record(shipment,True),status=201)


class DeliveriesAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        return page(request,shipment.deliveries.select_related('actor').order_by('-id'),delivery_record)
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True);key,digest,previous=self.replay(DeliveryReceipt,shipment)
        if previous:return Response({**record(shipment,True),'changed_delivery':delivery_record(previous)})
        stale=self.stale(shipment)
        if stale is not None:return stale
        data=DeliveryInput(data=self.body(),context={'tenant':shipment.manufacturer,'shipment':shipment});data.is_valid(raise_exception=True)
        receipt=services.delivery(shipment,request.user,dict(data.validated_data),key,digest)
        return Response({**record(shipment,True),'changed_delivery':delivery_record(receipt)},status=201)


class ReturnsAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        return page(request,shipment.return_receipts.select_related('actor','location').order_by('-id'),lambda row:{'id':row.pk,'delivery_line':row.delivery_line_id,'received_at':row.received_at,'accepted_quantity':str(row.accepted_quantity),'scrap_quantity':str(row.scrap_quantity),'location':row.location.code if row.location_id else '', 'inspection_notes':row.inspection_notes,'proof':row.proof_id,'actor':row.actor.username})
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True);key,digest,previous=self.replay(ReturnReceipt,shipment)
        if previous:return Response(record(shipment,True))
        stale=self.stale(shipment)
        if stale is not None:return stale
        data=ReturnInput(data=self.body(),context={'tenant':shipment.manufacturer,'shipment':shipment});data.is_valid(raise_exception=True)
        services.receive_return(shipment,request.user,dict(data.validated_data),key,digest);return Response(record(shipment,True),status=201)


class ReturnSourcesAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        qs=DeliveryLine.objects.filter(manufacturer=shipment.manufacturer,receipt__shipment=shipment).annotate(returned_good=Sum('returns__accepted_quantity',default=0),returned_scrap=Sum('returns__scrap_quantity',default=0)).annotate(remaining=F('damaged_quantity')+F('refused_quantity')-F('returned_good')-F('returned_scrap')).filter(remaining__gt=0).select_related('receipt','pack_line__pack','pack_line__balance__item').order_by('-id')
        search=request.GET.get('search','').strip()
        if search:qs=qs.filter(Q(receipt__receipt_reference__icontains=search)|Q(pack_line__pack__reference__icontains=search)|Q(pack_line__balance__item__code__icontains=search))
        return page(request,qs,lambda row:{'id':row.pk,'receipt_reference':row.receipt.receipt_reference,'pack_reference':row.pack_line.pack.reference,'item':row.pack_line.item_snapshot,'remaining':str(row.remaining)})


class LossesAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        return page(request,shipment.losses.select_related('actor').order_by('-id'),lambda row:{'id':row.pk,'pack_line':row.pack_line_id,'quantity':str(row.quantity),'reason':row.reason,'claim_reference':row.claim_reference,'proof':row.proof_id,'created_at':row.created_at,'actor':row.actor.username})
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True);key,digest,previous=self.replay(TransitLoss,shipment)
        if previous:return Response(record(shipment,True))
        stale=self.stale(shipment)
        if stale is not None:return stale
        data=LossInput(data=self.body(),context={'tenant':shipment.manufacturer,'shipment':shipment});data.is_valid(raise_exception=True)
        values=dict(data.validated_data);values.pop('loss_confirmed')
        services.loss(shipment,request.user,values,key,digest);return Response(record(shipment,True),status=201)


class ShipmentHistoryAPI(ShipmentAPIBase):
    def get(self,request,*args,**kwargs):
        shipment=self.shipment()
        return page(request,shipment.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'reason':event.reason,'actor':event.actor.username,'snapshot':event.snapshot,'created_at':event.created_at})


class ShipmentAttachmentAPI(ShipmentAPIBase):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        shipment=self.shipment(locked=True)
        if shipment.status=='cancelled':raise ValidationError({'status':'Cancelled shipments do not accept evidence.'})
        if shipment.attachments.count()>=40:raise ValidationError({'file':'At most 40 evidence files per shipment.'})
        kind=serializers.ChoiceField(choices=[choice[0] for choice in ShipmentAttachment._meta.get_field('kind').choices]).run_validation(request.data.get('kind'))
        attachment=ShipmentAttachment.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,kind=kind,uploaded_by=request.user,**stored_private_document(request.FILES.get('file'),'shipment_attachments'))
        services.changed(shipment,request.user,'attachment_added',kind.replace('_',' ')+' · '+attachment.original_name)
        return Response(record(shipment,True),status=201)
    def get(self,request,*args,**kwargs):
        shipment=self.shipment();attachment=get_object_or_404(ShipmentAttachment,manufacturer=shipment.manufacturer,shipment=shipment,pk=kwargs['attachment'])
        response=FileResponse(attachment.file.open('rb'),as_attachment=True,filename=attachment.original_name,content_type=attachment.content_type)
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff';return response
