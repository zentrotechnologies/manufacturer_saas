import re
from decimal import Decimal
from rest_framework import serializers
from Commercial.models import Document
from ManufacturingSupply.models import Location
from ManufacturingProduction.serializers import StrictInput
from .models import Shipment,Pack,PackLine,DeliveryLine,ShipmentAttachment


def phone(value):
    if value and (not re.fullmatch(r'[+()\d .-]{7,25}',value) or len(re.sub(r'\D','',value))<7):
        raise serializers.ValidationError('Enter a valid contact number with country/area code where needed.')
    return value


class ShipmentInput(serializers.ModelSerializer):
    transport_mode=serializers.ChoiceField(choices=['road','rail','sea','air','courier','customer_pickup'])
    order=serializers.PrimaryKeyRelatedField(queryset=Document.objects.none())
    packages=serializers.ListField(child=serializers.PrimaryKeyRelatedField(queryset=Pack.objects.none()),min_length=1,max_length=100)
    class Meta:
        model=Shipment
        fields=['order','packages','planned_dispatch','expected_delivery','transport_mode','carrier_name','vehicle_number','driver_name','driver_phone',
            'tracking_reference','document_reference','delivery_contact','delivery_phone','destination_address','instructions','notes']
        extra_kwargs={field:{'max_length':4000} for field in ['destination_address','instructions','notes']}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['order'].queryset=Document.objects.filter(manufacturer=tenant,kind='sales_order',status='confirmed')
            self.fields['packages'].child.queryset=Pack.objects.filter(manufacturer=tenant,status='packed')
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)
    def validate(self,data):
        start=data.get('planned_dispatch',getattr(self.instance,'planned_dispatch',None));end=data.get('expected_delivery',getattr(self.instance,'expected_delivery',None))
        if start and end and end<start:raise serializers.ValidationError({'expected_delivery':'Expected delivery cannot precede planned dispatch.'})
        for field in ['delivery_phone','driver_phone']:
            if field in data:
                try:phone(data[field])
                except serializers.ValidationError as error:raise serializers.ValidationError({field:error.detail})
        return data


class DispatchChecks(StrictInput):
    packages_checked=serializers.BooleanField(default=False)
    documents_checked=serializers.BooleanField(default=False)
    transport_checked=serializers.BooleanField(default=False)


class ShipmentActionInput(StrictInput):
    action=serializers.ChoiceField(choices=['submit','approve','reject','withdraw','reopen','cancel','dispatch','close'])
    reason=serializers.CharField(min_length=10,max_length=4000)
    checks=DispatchChecks(required=False,default=dict)


class TransitInput(StrictInput):
    kind=serializers.ChoiceField(choices=['in_transit','out_for_delivery','delayed','failed_attempt'])
    occurred_at=serializers.DateTimeField()
    location=serializers.CharField(max_length=200)
    reference=serializers.CharField(max_length=200,required=False,allow_blank=True,default='')
    notes=serializers.CharField(min_length=10,max_length=4000)


class DeliveryLineInput(StrictInput):
    pack_line=serializers.PrimaryKeyRelatedField(queryset=PackLine.objects.none())
    accepted_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    damaged_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    refused_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    notes=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('shipment'):self.fields['pack_line'].queryset=PackLine.objects.filter(manufacturer=self.context['tenant'],pack__shipment=self.context['shipment']).select_related('pack','balance__item')


class EvidenceInput(StrictInput):
    proof=serializers.PrimaryKeyRelatedField(queryset=ShipmentAttachment.objects.none())
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('shipment'):self.fields['proof'].queryset=ShipmentAttachment.objects.filter(manufacturer=self.context['tenant'],shipment=self.context['shipment'])


class DeliveryInput(EvidenceInput):
    occurred_at=serializers.DateTimeField()
    recipient_name=serializers.CharField(min_length=2,max_length=150)
    recipient_phone=serializers.CharField(max_length=25,required=False,allow_blank=True,default='')
    receipt_reference=serializers.CharField(max_length=200)
    notes=serializers.CharField(min_length=10,max_length=4000)
    lines=DeliveryLineInput(many=True,allow_empty=False,max_length=100)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['lines']=DeliveryLineInput(many=True,context=self.context,allow_empty=False,max_length=100)
    def validate_recipient_phone(self,value):return phone(value)


class ReturnInput(EvidenceInput):
    delivery_line=serializers.PrimaryKeyRelatedField(queryset=DeliveryLine.objects.none())
    received_at=serializers.DateTimeField()
    accepted_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    scrap_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none(),required=False,allow_null=True,default=None)
    inspection_notes=serializers.CharField(min_length=20,max_length=4000)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('shipment'):
            self.fields['delivery_line'].queryset=DeliveryLine.objects.filter(manufacturer=self.context['tenant'],receipt__shipment=self.context['shipment']).select_related('receipt','pack_line__balance__item','pack_line__pack')
            self.fields['location'].queryset=Location.objects.filter(manufacturer=self.context['tenant'],active=True)


class LossInput(EvidenceInput):
    pack_line=serializers.PrimaryKeyRelatedField(queryset=PackLine.objects.none())
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    reason=serializers.CharField(min_length=20,max_length=4000)
    claim_reference=serializers.CharField(max_length=200)
    loss_confirmed=serializers.BooleanField()
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('shipment'):self.fields['pack_line'].queryset=PackLine.objects.filter(manufacturer=self.context['tenant'],pack__shipment=self.context['shipment']).select_related('pack','balance__item')
    def validate_loss_confirmed(self,value):
        if not value:raise serializers.ValidationError('Explicitly confirm the evidenced transit loss before writing it off.')
        return value
