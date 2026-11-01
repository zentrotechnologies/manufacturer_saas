from decimal import Decimal
from rest_framework import serializers
from core.models import Membership
from ManufacturingEngineering.models import Package
from ManufacturingSupply.models import Location,Balance
from .models import Job,Material,Reservation,MaterialEntry,OutputReport


class StrictInput(serializers.Serializer):
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)


class OperationInput(StrictInput):
    name=serializers.CharField(max_length=100)
    instructions=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')
    assignee=serializers.PrimaryKeyRelatedField(queryset=Membership.objects.none(),required=False,allow_null=True,default=None)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('tenant'):self.fields['assignee'].queryset=Membership.objects.filter(manufacturer=self.context['tenant'],active=True,user__is_active=True)


class JobInput(serializers.ModelSerializer):
    package=serializers.PrimaryKeyRelatedField(queryset=Package.objects.none())
    parent_material=serializers.PrimaryKeyRelatedField(queryset=Material.objects.none(),required=False,allow_null=True)
    output_location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none())
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    operations=serializers.ListField(child=serializers.DictField(),max_length=50,required=False)
    material_steps=serializers.ListField(child=serializers.DictField(),max_length=100,required=False)
    class Meta:
        model=Job
        fields=['package','parent_material','title','quantity','planned_start','due_date','output_location','instructions','operations','material_steps']
        extra_kwargs={'instructions':{'max_length':4000}}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('tenant'):
            tenant=self.context['tenant']
            self.fields['package'].queryset=Package.objects.filter(manufacturer=tenant,status__in=['released','superseded'])
            self.fields['parent_material'].queryset=Material.objects.filter(manufacturer=tenant,supply_route='make')
            self.fields['output_location'].queryset=Location.objects.filter(manufacturer=tenant,active=True)
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)
    def validate_operations(self,values):
        result=[]
        for index,value in enumerate(values,1):
            serializer=OperationInput(data=value,context=self.context)
            if not serializer.is_valid():raise serializers.ValidationError({str(index):serializer.errors})
            result.append(dict(serializer.validated_data))
        if not result:raise serializers.ValidationError('Define at least one operation.')
        return result
    def validate_material_steps(self,values):
        result=[]
        for value in values:
            if set(value)!={'material','operation_position'}:raise serializers.ValidationError('Provide material ID and operation_position only.')
            result.append({key:serializers.IntegerField(min_value=1).run_validation(value[key]) for key in value})
        return result
    def validate(self,data):
        if self.instance:
            for field in ['package','parent_material']:
                if field in data and data[field]!=getattr(self.instance,field):raise serializers.ValidationError({field:'Job source is permanent. Cancel an unused job and create a replacement if required.'})
        elif 'material_steps' in data:raise serializers.ValidationError({'material_steps':'Save the job first, then assign its material IDs to operations.'})
        return data


class ActionInput(StrictInput):
    action=serializers.ChoiceField(choices=['submit','approve','release','start','complete','short_complete','close','reject','reopen','withdraw','cancel'])
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')


class MaterialActionInput(StrictInput):
    action=serializers.ChoiceField(choices=['reserve','release','issue','return','consume','scrap'])
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    balance=serializers.PrimaryKeyRelatedField(queryset=Balance.objects.none(),required=False,allow_null=True)
    reservation=serializers.PrimaryKeyRelatedField(queryset=Reservation.objects.none(),required=False,allow_null=True)
    source_issue=serializers.PrimaryKeyRelatedField(queryset=MaterialEntry.objects.none(),required=False,allow_null=True)
    location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none(),required=False,allow_null=True)
    reason=serializers.CharField(max_length=2000)
    variance_authorized=serializers.BooleanField(default=False)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['balance'].queryset=Balance.objects.filter(manufacturer=tenant)
            self.fields['reservation'].queryset=Reservation.objects.filter(manufacturer=tenant,remaining__gt=0)
            self.fields['source_issue'].queryset=MaterialEntry.objects.filter(manufacturer=tenant,kind='issue')
            self.fields['location'].queryset=Location.objects.filter(manufacturer=tenant,active=True)


class OperationLogInput(StrictInput):
    kind=serializers.ChoiceField(choices=['production','rework'],default='production')
    source_output=serializers.PrimaryKeyRelatedField(queryset=OutputReport.objects.none(),required=False,allow_null=True)
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    good_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0)
    minutes=serializers.DecimalField(max_digits=10,decimal_places=2,min_value=0)
    operator_name=serializers.CharField(max_length=200)
    notes=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('tenant'):self.fields['source_output'].queryset=OutputReport.objects.filter(manufacturer=self.context['tenant'],status='posted',rework_quantity__gt=0)
    def validate(self,data):
        if data['good_quantity']>data['quantity']:raise serializers.ValidationError({'good_quantity':'Good quantity cannot exceed processed quantity.'})
        return data


class OutputInput(StrictInput):
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    parent=serializers.PrimaryKeyRelatedField(queryset=OutputReport.objects.none(),required=False,allow_null=True)
    location=serializers.PrimaryKeyRelatedField(queryset=Location.objects.none())
    lot=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('tenant'):
            self.fields['parent'].queryset=OutputReport.objects.filter(manufacturer=self.context['tenant'],status='posted',rework_quantity__gt=0)
            self.fields['location'].queryset=Location.objects.filter(manufacturer=self.context['tenant'],active=True)
    def validate_lot(self,value):
        value=value.strip().upper()
        if any(ord(c)<32 for c in value):raise serializers.ValidationError('Control characters are not allowed in lot/serial identifiers.')
        return value


class InspectionInput(StrictInput):
    accepted_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0)
    scrap_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0)
    rework_quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0)
    inspection_notes=serializers.CharField(max_length=4000)
