from core.permissions import require_capability
import hashlib,json,uuid
from decimal import Decimal
from django.db import transaction,IntegrityError
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError,PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from core.business_views import membership
from core.common import page
from core.uploads import stored_private_document
from .models import Document,Line,Location,Balance,Movement,Event,Attachment
from .serializers import DocumentInput,ActionInput,LocationInput
from . import services


def record(document,detail=False):
    result={'id':document.pk,'kind':document.kind,'reference':document.reference,'status':document.status,
        'version':document.version,'source':document.source_id,'package':document.package_id,'vendor':document.vendor_id,
        'vendor_snapshot':document.vendor_snapshot,'document_date':document.document_date,'expected_date':document.expected_date,
        'currency':document.currency,'total_amount':str(document.total_amount),'created_at':document.created_at,
        'source_reference':document.source.reference if document.source_id else '',
        'package_reference':document.package.reference if document.package_id else ''}
    if detail:
        result.update(services.snapshot(document));result.update(source=document.source_id,package=document.package_id,vendor=document.vendor_id,
            vendor_snapshot=document.vendor_snapshot,from_location=document.from_location_id,to_location=document.to_location_id,
            from_location_name=document.from_location.name if document.from_location_id else '',
            to_location_name=document.to_location.name if document.to_location_id else '')
        result['lines']=[]
        for line in document.lines.select_related('item','source_line'):
            values={field:getattr(line,field) for field in ['id','position','item_snapshot','quantity','required_quantity','accepted_quantity','lot','return_bucket','unit_price','tax_percent','base_amount','tax_amount','notes']}
            values={key:str(value) if isinstance(value,Decimal) else value for key,value in values.items()}
            values.update(item=line.item_id,source_line=line.source_line_id)
            if document.kind=='request':values['remaining_quantity']=str(services.remaining(line))
            if document.kind=='purchase':values.update(accepted_to_date=str(services.accepted(line)),remaining_quantity=str(max(Decimal('0'),line.quantity-services.accepted(line))))
            if document.kind=='receipt':values.update(returnable_accepted=str(line.accepted_quantity-services.returned(line,'accepted')),returnable_rejected=str(line.quantity-line.accepted_quantity-services.returned(line,'rejected')))
            result['lines'].append(values)
        result['attachments']=list(document.attachments.order_by('id').values('id','original_name','size','created_at'))
        result['children']=list(document.children.order_by('-id').values('id','kind','reference','status'))
    return result


class TenantAPI(GenericAPIView):
    def tenant(self,writing=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'supply', writing=writing)
        if writing:services.lock_tenant(member.manufacturer)
        return member.manufacturer

    def document(self,locked=False):
        tenant=self.tenant(writing=locked)
        qs=Document.objects.select_for_update() if locked else Document.objects.all()
        return get_object_or_404(qs,manufacturer=tenant,pk=self.kwargs['pk'])

    def stale(self,record,version):
        if type(version) is not int or record.version!=version:return Response({'detail':'This record changed. Reload before continuing.'},status=409)


class DocumentsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant()
        qs=Document.objects.filter(manufacturer=tenant).select_related('source','package').order_by('-id')
        for field in ['kind','status','source','package']:
            value=request.GET.get(field)
            if value:
                if field in ['source','package'] and not value.isdigit():raise ValidationError({field:'Choose a valid identifier.'})
                qs=qs.filter(**{field:value})
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(vendor__name__icontains=query)|Q(external_reference__icontains=query)|Q(invoice_reference__icontains=query)|Q(package__reference__icontains=query)|Q(source__reference__icontains=query)|Q(notes__icontains=query))
        return page(request,qs,record)

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True)
        values=dict(request.data);key=serializers.UUIDField().run_validation(values.pop('client_request_id',str(uuid.uuid4())))
        request_hash=hashlib.sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()
        existing=Document.objects.filter(manufacturer=tenant,client_request_id=key).first()
        if existing:
            if existing.request_hash!=request_hash:return Response({'detail':'This request ID was already used for different content.'},status=409)
            return Response(record(existing,True))
        data=DocumentInput(data=values,context={'tenant':tenant});data.is_valid(raise_exception=True)
        document=services.create(tenant,request.user,dict(data.validated_data),key,request_hash)
        return Response(record(document,True),status=201)


class DocumentAPI(TenantAPI):
    def get(self,request,*args,**kwargs):return Response(record(self.document(),True))

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        document=self.document(locked=True);stale=self.stale(document,request.data.get('version'))
        if stale is not None:return stale
        if document.status!='draft':raise ValidationError({'status':'Only drafts may be edited. Use the controlled correction/cancellation workflow.'})
        values={key:value for key,value in request.data.items() if key!='version'}
        data=DocumentInput(document,data=values,context={'tenant':document.manufacturer});data.is_valid(raise_exception=True)
        changes=dict(data.validated_data);lines=changes.pop('lines',[])
        for key,value in changes.items():setattr(document,key,value)
        services.check_identity(document)
        if document.kind=='purchase':document.vendor_snapshot=services.vendor_snapshot(document.vendor)
        document.version+=1;document.save();services.save_lines(document,lines);services.audit(document,request.user,'edited')
        return Response(record(document,True))


class ActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        document=self.document(locked=True)
        data=ActionInput(data=request.data);data.is_valid(raise_exception=True)
        stale=self.stale(document,data.validated_data['version'])
        if stale is not None:return stale
        return Response(record(services.transition(document,request.user,data.validated_data['action'],data.validated_data['reason']),True))


class LocationsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();qs=Location.objects.filter(manufacturer=tenant).order_by('name','id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(code__icontains=query)|Q(name__icontains=query))
        active=request.GET.get('active','true')
        if active not in ['true','false','all']:raise ValidationError({'active':'Choose true, false or all.'})
        if active!='all':qs=qs.filter(active=active=='true')
        return page(request,qs,lambda location:{'id':location.pk,'version':location.version,'active':location.active,**LocationInput(location).data})

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True);data=LocationInput(data=request.data,context={'tenant':tenant});data.is_valid(raise_exception=True)
        location=data.save(manufacturer=tenant)
        Event.objects.create(manufacturer=tenant,location=location,actor=request.user,action='location_created',snapshot=LocationInput(location).data)
        return Response({'id':location.pk,'version':location.version,'active':True,**data.data},status=201)


class LocationAPI(TenantAPI):
    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True);location=get_object_or_404(Location.objects.select_for_update(),manufacturer=tenant,pk=kwargs['location'])
        stale=self.stale(location,request.data.get('version'))
        if stale is not None:return stale
        values=dict(request.data);values.pop('version',None)
        reason=''
        if 'active' in values:
            if set(values)-{'active','reason'} or type(values['active']) is not bool:raise ValidationError({'detail':'Change status separately, using true/false and a reason.'})
            reason=serializers.CharField(max_length=1000).run_validation(values.get('reason',''))
            if not values['active'] and Balance.objects.filter(manufacturer=tenant,location=location,quantity__gt=0).exists():raise ValidationError({'active':'Move or reconcile all stock before deactivating this location.'})
            location.active=values['active'];location.version+=1;location.save()
        else:
            data=LocationInput(location,data=values,partial=True,context={'tenant':tenant});data.is_valid(raise_exception=True);location=data.save(version=location.version+1)
        Event.objects.create(manufacturer=tenant,location=location,actor=request.user,action='location_updated',reason=reason,snapshot={'active':location.active,'version':location.version,**LocationInput(location).data})
        return Response({'id':location.pk,'active':location.active,'version':location.version,**LocationInput(location).data})


class BalancesAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();qs=Balance.objects.filter(manufacturer=tenant).select_related('item','location').order_by('item__code','location__code','lot')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(item__code__icontains=query)|Q(item__name__icontains=query)|Q(location__code__icontains=query)|Q(location__name__icontains=query)|Q(lot__icontains=query))
        for field in ['item','location']:
            value=request.GET.get(field)
            if value:
                if not value.isdigit():raise ValidationError({field:'Choose a valid ID.'})
                qs=qs.filter(**{field:value})
        return page(request,qs,lambda balance:{'id':balance.pk,'item':balance.item_id,'code':balance.item.code,'name':balance.item.name,'unit':balance.item.unit,
            'location':balance.location_id,'location_code':balance.location.code,'lot':balance.lot,'tracking':balance.tracking,
            'quantity':str(balance.quantity),'reserved':str(balance.reserved),'available':str(balance.quantity-balance.reserved)})


class MovementsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();qs=Movement.objects.filter(manufacturer=tenant).select_related('balance__location','document','actor').order_by('-id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(balance__item__code__icontains=query)|Q(balance__item__name__icontains=query)|Q(balance__location__code__icontains=query)|Q(balance__lot__icontains=query)|Q(document__reference__icontains=query)|Q(reference_label__icontains=query)|Q(actor__username__icontains=query))
        balance=request.GET.get('balance')
        if balance:
            if not balance.isdigit():raise ValidationError({'balance':'Choose a valid balance ID.'})
            qs=qs.filter(balance_id=balance)
        document=request.GET.get('document')
        if document:
            if not document.isdigit():raise ValidationError({'document':'Choose a valid document ID.'})
            qs=qs.filter(document_id=document)
        production_job=request.GET.get('production_job')
        if production_job:
            if not production_job.isdigit():raise ValidationError({'production_job':'Choose a valid job ID.'})
            qs=qs.filter(source_key__startswith=f'production:{production_job}:')
        return page(request,qs,lambda movement:{'id':movement.pk,'item':movement.item_snapshot,'location':movement.balance.location.code,
            'lot':movement.balance.lot,'quantity':str(movement.quantity),'balance_after':str(movement.balance_after),
            'source_kind':movement.source_kind,'document_id':movement.document_id,'reference':movement.reference_label or (movement.document.reference if movement.document_id else movement.source_key),
            'shipment_id':int(movement.source_key.split(':')[1]) if movement.source_key.startswith(('dispatch:','shipment-return:')) and movement.source_key.split(':')[1].isdigit() else None,
            'production_job_id':int(movement.source_key.split(':')[1]) if movement.source_key.startswith('production:') and movement.source_key.split(':')[1].isdigit() else None,
            'actor':movement.actor.username,'reason':movement.reason,'created_at':movement.created_at})


class HistoryAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        document=self.document()
        return page(request,document.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'actor':event.actor.username,'reason':event.reason,'snapshot':event.snapshot,'created_at':event.created_at})


class AttachmentAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        document=self.document(locked=True)
        if document.status=='cancelled':raise ValidationError({'status':'Cannot add files to cancelled documents.'})
        if document.attachments.count()>=20:raise ValidationError({'file':'At most 20 attachments per document.'})
        attachment=Attachment.objects.create(manufacturer=document.manufacturer,document=document,uploaded_by=request.user,**stored_private_document(request.FILES.get('file'),'supply_documents'))
        document.version+=1;document.save();services.audit(document,request.user,'attachment_added',attachment.original_name)
        return Response(record(document,True),status=201)

    def get(self,request,*args,**kwargs):
        document=self.document();attachment=get_object_or_404(Attachment,manufacturer=document.manufacturer,document=document,pk=kwargs['attachment'])
        response=FileResponse(attachment.file.open('rb'),as_attachment=True,filename=attachment.original_name,content_type=attachment.content_type)
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff';return response
