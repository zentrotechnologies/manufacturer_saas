import re
from rest_framework import serializers
from .models import Item, Party


class MasterInput(serializers.ModelSerializer):
    def to_internal_value(self, data):
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({'detail': 'Unknown fields: ' + ', '.join(sorted(unknown))})
        return super().to_internal_value(data)

    def validate_code(self, value):
        value = value.strip().upper()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._/-]{0,39}', value):
            raise serializers.ValidationError('Use up to 40 letters, digits, dots, underscores, slashes or hyphens, starting with a letter or digit.')
        model = self.Meta.model
        qs = model.objects.filter(manufacturer=self.context['tenant'], code__iexact=value)
        if self.instance: qs = qs.exclude(pk=self.instance.pk)
        if qs.exists(): raise serializers.ValidationError('This code already exists, including inactive records. Use another code or reactivate the existing record.')
        if self.instance and value != self.instance.code:
            raise serializers.ValidationError('Codes are permanent. Create another record if a different code is needed.')
        return value


class ItemInput(MasterInput):
    class Meta:
        model = Item
        fields = ['code','name','item_type','unit','supply_route','description','specifications','hsn_code','tax_percent','reorder_level','lead_time_days','tracking']

    def validate_hsn_code(self, value):
        if value and not re.fullmatch(r'\d{4}|\d{6}|\d{8}', value):
            raise serializers.ValidationError('Use a 4, 6 or 8 digit HSN/SAC code.')
        return value

    def validate(self, data):
        values = {field: getattr(self.instance, field) for field in ['item_type','unit','tracking','supply_route']} if self.instance else {}
        values.update(data)
        for field in ['description','specifications']:
            if len(data.get(field,''))>4000: raise serializers.ValidationError({field:'Use at most 4000 characters.'})
        if self.instance:
            for field in ['item_type','unit','tracking']:
                if values[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field:'This stock identity is permanent. Create a new item to change type, base unit or tracking.'})
        if values.get('tracking') == 'serial' and values.get('unit') != 'NOS':
            raise serializers.ValidationError({'unit':'Serial-tracked items must use NOS.'})
        if values.get('item_type') == 'service' and (values.get('tracking') != 'none' or values.get('supply_route') != 'buy'):
            raise serializers.ValidationError({'item_type':'Services use Buy and no stock tracking.'})
        if values.get('item_type') in ['raw','purchased'] and values.get('supply_route') != 'buy':
            raise serializers.ValidationError({'supply_route':'Raw materials and purchased components use Buy. Use Made component for in-house manufacture.'})
        for field,maximum in [('lead_time_days',3650),('tax_percent',100),('reorder_level',99999999999)]:
            if field in data and not 0 <= data[field] <= maximum:
                raise serializers.ValidationError({field:f'Enter a value between 0 and {maximum}.'})
        if values.get('item_type') == 'service' and data.get('reorder_level',0):
            raise serializers.ValidationError({'reorder_level':'Services do not have a stock reorder level.'})
        return data


class PartyInput(MasterInput):
    class Meta:
        model = Party
        fields = ['code','name','kind','legal_name','contact_person','email','phone','gstin','billing_address','shipping_address','payment_terms','credit_days','notes']

    def validate_phone(self, value):
        if value and (not re.fullmatch(r'[+\d ()-]{7,25}',value) or len(re.sub(r'\D','',value)) < 7):
            raise serializers.ValidationError('Enter a valid phone number with country/area code.')
        return value

    def validate_gstin(self, value):
        value=value.upper()
        if value and not re.fullmatch(r'\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]',value):
            raise serializers.ValidationError('Enter a valid 15-character GSTIN format.')
        return value

    def validate(self, data):
        values = {name: getattr(self.instance,name) for name in ['email','phone','billing_address']} if self.instance else {}
        values.update(data)
        if not values.get('email') and not values.get('phone'):
            raise serializers.ValidationError({'email':'Provide an email address or phone number.'})
        if not values.get('billing_address','').strip():
            raise serializers.ValidationError({'billing_address':'A billing / registered address is required.'})
        if data.get('credit_days',0)>365:
            raise serializers.ValidationError({'credit_days':'Credit days must be between 0 and 365.'})
        for field in ['billing_address','shipping_address','payment_terms','notes']:
            if len(data.get(field,''))>4000: raise serializers.ValidationError({field:'Use at most 4000 characters.'})
        return data
