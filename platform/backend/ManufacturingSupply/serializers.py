import re
from decimal import Decimal
from rest_framework import serializers
from ManufacturingEngineering.models import Package
from ManufacturingMasters.models import Item,Party
from .models import Document,Line,Location


class StrictInput(serializers.Serializer):
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown: raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)


class LineInput(StrictInput):
    item=serializers.PrimaryKeyRelatedField(queryset=Item.objects.none())
    source_line=serializers.PrimaryKeyRelatedField(queryset=Line.objects.none(),required=False,allow_null=True)
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    accepted_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,default=0)
    lot=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
    return_bucket=serializers.ChoiceField(choices=['accepted','rejected'],default='accepted')
    unit_price=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0,default=0)
    tax_percent=serializers.DecimalField(max_digits=5,decimal_places=2,min_value=0,max_value=100,default=0)
    notes=serializers.CharField(max_length=1000,required=False,allow_blank=True,default='')

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['item'].queryset=Item.objects.filter(manufacturer=tenant,active=True)
            self.fields['source_line'].queryset=Line.objects.filter(manufacturer=tenant)

    def validate_lot(self,value):
        value=value.strip().upper()
        if any(ord(c)<32 for c in value): raise serializers.ValidationError('Lot/serial identifiers cannot contain control characters.')
        return value

    def validate(self,data):
        if data['accepted_quantity']>data['quantity']: raise serializers.ValidationError({'accepted_quantity':'Accepted quantity cannot exceed received quantity.'})
        return data


class DocumentInput(serializers.ModelSerializer):
    source=serializers.PrimaryKeyRelatedField(queryset=Document.objects.none(),required=False,allow_null=True)
    package=serializers.PrimaryKeyRelatedField(queryset=Package.objects.none(),required=False,allow_null=True)
    vendor=serializers.PrimaryKeyRelatedField(queryset=Party.objects.none(),required=False,allow_null=True)
    from_location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none(),required=False,allow_null=True)
    to_location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none(),required=False,allow_null=True)
    currency=serializers.ChoiceField(choices=['INR','USD','EUR','GBP'],default='INR')
    lines=serializers.ListField(child=serializers.DictField(),max_length=1000,required=False,default=list)
    class Meta:
        model=Document
        fields=['kind','source','package','vendor','document_date','expected_date','external_reference','invoice_reference',
            'payment_terms','delivery_terms','currency','from_location','to_location','adjustment_direction','notes','lines']
        extra_kwargs={name:{'max_length':4000} for name in ['notes','payment_terms','delivery_terms']}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['source'].queryset=Document.objects.filter(manufacturer=tenant)
            self.fields['package'].queryset=Package.objects.filter(manufacturer=tenant,status__in=['released','superseded'],kind='order')
            self.fields['vendor'].queryset=Party.objects.filter(manufacturer=tenant,active=True,kind__in=['vendor','both'])
            for field in ['from_location','to_location']:self.fields[field].queryset=Location.objects.filter(manufacturer=tenant,active=True)

    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown: raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)

    def validate_lines(self,values):
        result=[]
        for index,values in enumerate(values,1):
            line=LineInput(data=values,context=self.context)
            if not line.is_valid(): raise serializers.ValidationError({str(index):line.errors})
            result.append(dict(line.validated_data))
        return result

    def validate(self,data):
        current=self.instance
        if current:
            for name in ['kind','source','package']:
                if name in data and data[name]!=getattr(current,name):
                    raise serializers.ValidationError({name:'Document identity and source are permanent. Cancel an unused draft and create another if necessary.'})
        return data


class ActionInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    action=serializers.ChoiceField(choices=['submit','approve','reject','withdraw','reopen','issue','post','close','cancel'])
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')


class LocationInput(serializers.ModelSerializer):
    class Meta:
        model=Location
        fields=['code','name','address']
        extra_kwargs={'address':{'max_length':4000}}

    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)

    def validate_code(self,value):
        value=value.upper().strip()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._/-]{0,39}',value): raise serializers.ValidationError('Use a short permanent code with letters/digits and . _ / - only.')
        if self.instance and value!=self.instance.code: raise serializers.ValidationError('Location codes are permanent.')
        qs=Location.objects.filter(manufacturer=self.context['tenant'],code__iexact=value)
        if self.instance:qs=qs.exclude(pk=self.instance.pk)
        if qs.exists():raise serializers.ValidationError('This location code already exists, including inactive locations.')
        return value
