from decimal import Decimal
from rest_framework import serializers
from Commercial.models import Line as SalesLine
from ManufacturingMasters.models import Item
from .models import Package


class BOMLineInput(serializers.Serializer):
    item = serializers.PrimaryKeyRelatedField(queryset=Item.objects.none())
    quantity = serializers.DecimalField(max_digits=12,decimal_places=3,min_value=Decimal('.001'))
    scrap_percent = serializers.DecimalField(max_digits=5,decimal_places=2,min_value=0,max_value=100,default=0)
    supply_route = serializers.ChoiceField(choices=['buy','make'])
    child_bom = serializers.PrimaryKeyRelatedField(queryset=Package.objects.none(),required=False,allow_null=True)
    operation = serializers.CharField(max_length=100,required=False,allow_blank=True)
    notes = serializers.CharField(max_length=1000,required=False,allow_blank=True)

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['item'].queryset=Item.objects.filter(manufacturer=tenant,active=True)
            self.fields['child_bom'].queryset=Package.objects.filter(manufacturer=tenant,kind='standard',status='released')

    def validate(self,data):
        item=data['item'];child=data.get('child_bom');route=data['supply_route']
        if item.item_type=='service': raise serializers.ValidationError({'item':'Services are not physical BOM components. Record service costs in procurement separately.'})
        if item.supply_route!='mixed' and route!=item.supply_route:
            raise serializers.ValidationError({'supply_route':'Choose a route permitted by the item master.'})
        if route=='make' and (not child or child.output_item_id!=item.pk):
            raise serializers.ValidationError({'child_bom':'Make components require a released standard BOM for the same item.'})
        if route=='buy' and child: raise serializers.ValidationError({'child_bom':'Buy components must not link a manufacturing BOM.'})
        if item.tracking=='serial' and data['quantity']%1:
            raise serializers.ValidationError({'quantity':'Serial-tracked components require a whole number.'})
        return data


class PackageInput(serializers.ModelSerializer):
    output_item=serializers.PrimaryKeyRelatedField(queryset=Item.objects.none())
    order_line=serializers.PrimaryKeyRelatedField(queryset=SalesLine.objects.none(),required=False,allow_null=True)
    template=serializers.PrimaryKeyRelatedField(queryset=Package.objects.none(),required=False,allow_null=True)
    output_quantity=serializers.DecimalField(max_digits=12,decimal_places=3,min_value=Decimal('.001'),default=1)
    lines=serializers.ListField(child=serializers.DictField(),max_length=100,required=False,default=list)

    class Meta:
        model=Package
        fields=['kind','order_line','template','output_item','variant','title','specifications','output_quantity',
                'design_required','design_waiver','customer_approval_required','release_notes','lines']
        extra_kwargs={field:{'max_length':4000} for field in ['specifications','design_waiver','release_notes']}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        tenant=self.context.get('tenant')
        if tenant:
            self.fields['output_item'].queryset=Item.objects.filter(manufacturer=tenant,active=True,item_type__in=['made','subassembly','finished'],supply_route__in=['make','mixed'])
            self.fields['order_line'].queryset=SalesLine.objects.filter(manufacturer=tenant,document__kind='sales_order',document__status='confirmed',fulfilment_route='manufactured')
            self.fields['template'].queryset=Package.objects.filter(manufacturer=tenant,kind='standard',status='released')

    def to_internal_value(self,data):
        unknown=set(data)-set(self.fields)
        if unknown: raise serializers.ValidationError({'detail':'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)

    def validate_lines(self,values):
        result=[]
        for index,value in enumerate(values,1):
            unknown=set(value)-set(BOMLineInput().fields)
            if unknown: raise serializers.ValidationError(f'Component {index}: unknown fields: '+', '.join(sorted(unknown)))
            line=BOMLineInput(data=value,context=self.context)
            if not line.is_valid(): raise serializers.ValidationError({str(index):line.errors})
            result.append(dict(line.validated_data))
        return result

    def validate(self,data):
        instance=self.instance
        merged={field:getattr(instance,field) for field in ['kind','order_line','template','output_item','output_quantity','design_required','design_waiver','customer_approval_required']} if instance else {}
        merged.update(data)
        if merged.get('order_line') and merged['order_line'].fulfilment_route!='manufactured':
            raise serializers.ValidationError({'order_line':'Only manufactured lines require engineering.'})
        if merged['kind']=='order' and not merged.get('order_line'): raise serializers.ValidationError({'order_line':'Select a line from a confirmed sales order.'})
        if merged['kind']=='standard' and merged.get('order_line'): raise serializers.ValidationError({'order_line':'Standard BOMs are independent of sales orders.'})
        canonical=lambda unit:{'SQM':'M2','LITRE':'L'}.get(unit,unit)
        if merged.get('order_line') and canonical(merged['output_item'].unit)!=canonical(merged['order_line'].unit):
            raise serializers.ValidationError({'output_item':'The output item base unit must match the sales-order unit. Automatic unit conversion is not supported.'})
        if merged.get('template') and merged['template'].output_item_id!=merged['output_item'].pk:
            raise serializers.ValidationError({'template':'Template must be for the selected output item.'})
        if merged['kind']=='standard' and merged.get('template'):
            raise serializers.ValidationError({'template':'Use revision to modify a standard BOM; templates create order packages only.'})
        if instance:
            for field in ['kind','order_line','template','output_item','variant']:
                if field in data and data[field]!=getattr(instance,field):
                    raise serializers.ValidationError({field:'Package identity is permanent; create another package if needed.'})
        if merged['output_item'].tracking=='serial' and merged['output_quantity']%1:
            raise serializers.ValidationError({'output_quantity':'Serial-tracked output requires a whole-number batch.'})
        if merged.get('order_line') and merged['order_line'].item_id and merged['order_line'].item_id != merged['output_item'].pk:
            raise serializers.ValidationError({'output_item':'Choose the item linked to the sales order line.'})
        if merged['kind']=='standard': data['customer_approval_required']=False
        for line in data.get('lines',[]):
            if line['item'].pk==merged['output_item'].pk:
                raise serializers.ValidationError({'lines':'The output item cannot be its own component.'})
        return data


class ActionInput(serializers.Serializer):
    version=serializers.IntegerField(min_value=0)
    action=serializers.ChoiceField(choices=['submit','approve','reject','reopen','withdraw','customer_approve','release','revise','cancel'])
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True)


class DrawingInput(serializers.Serializer):
    version=serializers.IntegerField(min_value=0)
    kind=serializers.ChoiceField(choices=['drawing','evidence'])
    drawing_number=serializers.CharField(max_length=100)
    drawing_revision=serializers.CharField(max_length=30)
    title=serializers.CharField(max_length=200)
