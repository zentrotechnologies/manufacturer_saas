from decimal import Decimal
from rest_framework import serializers
from Commercial.models import Document,Line
from ManufacturingSupply.models import Balance
from ManufacturingProduction.models import OutputReport
from ManufacturingProduction.serializers import StrictInput
from .models import Pack


class ContentsInput(StrictInput):
    order_line=serializers.PrimaryKeyRelatedField(queryset=Line.objects.none())
    output=serializers.PrimaryKeyRelatedField(queryset=OutputReport.objects.none(),required=False,allow_null=True)
    balance=serializers.PrimaryKeyRelatedField(queryset=Balance.objects.none())
    quantity=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('.001'))
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['order_line'].queryset=Line.objects.filter(manufacturer=tenant,document__kind='sales_order',document__status='confirmed')
            self.fields['output'].queryset=OutputReport.objects.filter(manufacturer=tenant,status='posted',accepted_quantity__gt=0)
            self.fields['balance'].queryset=Balance.objects.filter(manufacturer=tenant).select_related('item','location')


class PackInput(serializers.ModelSerializer):
    package_type=serializers.ChoiceField(choices=['crate','carton','pallet','bundle','loose'],default='crate')
    order=serializers.PrimaryKeyRelatedField(queryset=Document.objects.none())
    lines=ContentsInput(many=True,allow_empty=False,max_length=100)
    class Meta:
        model=Pack
        fields=['order','package_type','net_weight','gross_weight','length_cm','width_cm','height_cm','marks','seal_number','handling_instructions','notes','lines']
        extra_kwargs={name:{'max_length':4000} for name in ['handling_instructions','notes']}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.context.get('tenant'):
            self.fields['order'].queryset=Document.objects.filter(manufacturer=self.context['tenant'],kind='sales_order',status='confirmed')
            self.fields['lines']=ContentsInput(many=True,context=self.context,allow_empty=False,max_length=100)
    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)
    def validate_lines(self,rows):
        required={'order_line','balance','quantity'}
        for position,row in enumerate(rows,1):
            if not required.issubset(row) or set(row)-required-{'output'}:raise serializers.ValidationError({str(position):'Each contents line requires order_line, output, balance and quantity, including when updating a draft.'})
        for row in rows: row.setdefault('output', None)
        return rows
    def validate(self,data):
        values={name:data.get(name,getattr(self.instance,name,None)) for name in ['net_weight','gross_weight','length_cm','width_cm','height_cm']}
        if any(value is None or value<=0 for value in values.values()):raise serializers.ValidationError({'measurements':'Enter positive weights in KG and dimensions in CM.'})
        if values['gross_weight']<values['net_weight']:raise serializers.ValidationError({'gross_weight':'Gross weight must include contents and packaging, and cannot be below net weight.'})
        return data


class ChecksInput(StrictInput):
    contents_checked=serializers.BooleanField(default=False)
    protection_checked=serializers.BooleanField(default=False)
    labels_checked=serializers.BooleanField(default=False)
    measurements_checked=serializers.BooleanField(default=False)


class ActionInput(StrictInput):
    action=serializers.ChoiceField(choices=['submit','approve_pack','reject','withdraw','reopen','unpack','cancel'])
    reason=serializers.CharField(max_length=4000,min_length=10)
    checks=ChecksInput(required=False,default=dict)
