import hashlib, json, uuid
from decimal import Decimal
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from core.common import page
from core.uploads import stored_private_document
from Commercial.models import Document, Line
from .models import ServiceAcceptance
from .views import TenantAPI
from .execution import order_rows, validate_acceptance, reconcile_delivery

class AcceptanceInput(serializers.Serializer):
    order_line=serializers.PrimaryKeyRelatedField(queryset=Line.objects.all())
    reversal_of=serializers.PrimaryKeyRelatedField(queryset=ServiceAcceptance.objects.all(),required=False,allow_null=True)
    quantity=serializers.DecimalField(max_digits=12,decimal_places=3,min_value=Decimal('0.001'))
    occurred_at=serializers.DateTimeField()
    customer_name=serializers.CharField(max_length=200)
    reference=serializers.CharField(max_length=150)
    notes=serializers.CharField(max_length=4000,min_length=10)
    client_request_id=serializers.UUIDField()
    file=serializers.FileField(write_only=True)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        order=self.context.get('order')
        if order:
            self.fields['order_line'].queryset=Line.objects.filter(manufacturer=order.manufacturer,document=order,fulfilment_route='service')
            self.fields['reversal_of'].queryset=ServiceAcceptance.objects.filter(manufacturer=order.manufacturer,order_line__document=order)
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)

class ExecutionAPI(TenantAPI):
    permission_module='commercial'
    def order(self,writing=False):
        tenant=self.tenant(writing=writing)
        return get_object_or_404(Document,manufacturer=tenant,kind='sales_order',status='confirmed',pk=self.kwargs['pk'])
    def get(self,request,*args,**kwargs):
        order=self.order()
        rows=order_rows(order)
        return Response({'order':order.pk,'reference':order.reference,'complete':bool(rows) and all(float(r['remaining'])==0 for r in rows),'lines':rows})

class AcceptancesAPI(ExecutionAPI):
    def get(self,request,*args,**kwargs):
        order=self.order()
        qs=ServiceAcceptance.objects.filter(manufacturer=order.manufacturer,order_line__document=order).select_related('actor').order_by('-id')
        return page(request,qs,lambda r:{'id':r.pk,'order_line':r.order_line_id,'quantity':str(r.quantity),'reversal_of':r.reversal_of_id,'reference':r.reference,'customer_name':r.customer_name,'notes':r.notes,'occurred_at':r.occurred_at,'actor':r.actor.username,'original_name':r.original_name})
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        order=self.order(writing=True)
        data=AcceptanceInput(data=request.data,context={'order':order});data.is_valid(raise_exception=True)
        values=dict(data.validated_data);key=values.pop('client_request_id');upload=values.pop('file')
        if upload.size>10*1024*1024:raise serializers.ValidationError({'file':'Evidence must not exceed 10 MB.'})
        digest_values={k:getattr(v,'pk',v) for k,v in values.items()}
        digest_values['file_sha256']=hashlib.sha256(upload.read()).hexdigest();upload.seek(0)
        digest=hashlib.sha256(json.dumps(digest_values,sort_keys=True,default=str).encode()).hexdigest()
        previous=ServiceAcceptance.objects.filter(manufacturer=order.manufacturer,client_request_id=key).first()
        if previous:
            if previous.request_hash!=digest:raise serializers.ValidationError({'client_request_id':'This request ID already identifies different acceptance evidence.'})
            return Response({'id':previous.pk,'replayed':True})
        validate_acceptance(order,values)
        contents=stored_private_document(upload,'service_acceptances')
        record=ServiceAcceptance.objects.create(manufacturer=order.manufacturer,actor=request.user,client_request_id=key,request_hash=digest,**values,**contents)
        reconcile_delivery(order,request.user)
        return Response({'id':record.pk},status=201)

class AcceptanceEvidenceAPI(ExecutionAPI):
    def get(self,request,*args,**kwargs):
        order=self.order()
        record=get_object_or_404(ServiceAcceptance,manufacturer=order.manufacturer,order_line__document=order,pk=kwargs['acceptance'])
        response=FileResponse(record.file.open('rb'),as_attachment=True,filename=record.original_name,content_type=record.content_type)
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff'
        return response
