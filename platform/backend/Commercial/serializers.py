import re
from decimal import Decimal
from rest_framework import serializers
from .models import Document
from .aircare import validate_details
from .offer_defaults import OFFER_DEFAULTS
from ManufacturingMasters.models import Item


class AircareLine(serializers.Serializer):
    version = serializers.ChoiceField(choices=[1], default=1)
    scope = serializers.ChoiceField(choices=['included', 'client'], default='included')
    machine = serializers.BooleanField(default=False)
    model = serializers.CharField(max_length=100, allow_blank=True, default='')
    cmh = serializers.CharField(max_length=60, allow_blank=True, default='')
    flow = serializers.CharField(max_length=60, allow_blank=True, default='')
    installation_rate = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, default=0)


def present_line_route(data):
    """Expose the quoted route for client work without an executable master link."""
    details = data.get('aircare_details')
    if details and details.get('scope') == 'client' and 'scope_route' in details:
        info = dict(details)
        data['fulfilment_route'] = info.pop('scope_route')
        data['aircare_details'] = info
    return data


class LineInput(serializers.Serializer):
    aircare_details = serializers.JSONField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        if getattr(self.context.get('tenant'), 'slug', None) == 'aircare':
            fields['unit'].choices = [*fields['unit'].choices, 'Sqft']
        return fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get('aircare_details'):
            data.pop('aircare_details', None)
        return present_line_route(data)

    def validate_aircare_details(self, value):
        tenant = self.context.get('tenant')
        if not tenant or tenant.slug != 'aircare' or not isinstance(value, dict):
            raise serializers.ValidationError('Aircare line details require an Aircare document.')
        details = AircareLine(data=value)
        if set(value) - set(details.fields):
            raise serializers.ValidationError('Unknown Aircare item field.')
        details.is_valid(raise_exception=True)
        data = dict(details.data)
        if not data['machine']:
            data.update(model='', cmh='', flow='')
        return data

    def validate(self, attrs):
        details = attrs.get('aircare_details')
        if details:
            if attrs.get('supply') or attrs.get('installation'):
                raise serializers.ValidationError('Fixed charges cannot be combined with rates.')
            attrs.update(supply=None, installation=None)
            if details['scope'] == 'client':
                attrs.update(unit_price=Decimal(0), discount_percent=Decimal(0), tax_percent=Decimal(0))
                details['installation_rate'] = '0.00'
        return attrs

    item = serializers.PrimaryKeyRelatedField(queryset=Item.objects.all(), required=False, allow_null=True)
    fulfilment_route = serializers.ChoiceField(choices=["manufactured", "purchased", "service"], default="manufactured")
    description = serializers.CharField(max_length=1000)
    specifications = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    hsn_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    unit = serializers.ChoiceField(choices=['NOS', 'SET', 'KG', 'G', 'TON', 'M', 'MM', 'M2', 'M3', 'L', 'SQM', 'LITRE', 'HOUR'])
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal('.001'))
    supply = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True)
    installation = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True)
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, default=0)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0)
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0)


class DocumentInput(serializers.ModelSerializer):
    items = LineInput(many=True, allow_empty=True)
    currency = serializers.ChoiceField(choices=['INR', 'USD', 'EUR', 'GBP'], default='INR')
    enquiry_channel = serializers.ChoiceField(choices=['direct', 'email', 'phone', 'website', 'referral'], default='direct')
    freight_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, default=0)

    class Meta:
        model = Document
        fields = ['customer_name', 'contact_person', 'customer_email', 'customer_phone', 'customer_gstin',
            'billing_address', 'shipping_address', 'subject', 'document_date', 'enquiry_channel', 'currency',
            'requested_delivery', 'valid_until', 'delivery_date', 'customer_po', 'customer_po_date',
            'payment_terms', 'delivery_terms', 'warranty_terms', 'notes', 'freight_amount', 'enquiry_details', 'quotation_details', 'items']
        extra_kwargs = {name: {'max_length': 4000} for name in ['billing_address', 'shipping_address', 'payment_terms', 'delivery_terms', 'warranty_terms', 'notes']}

    def validate_quotation_details(self, value):
        tenant = self.context.get('tenant') or getattr(self.instance, 'manufacturer', None)
        if not isinstance(value, dict) or (value and (not tenant or tenant.slug != 'aircare')):
            raise serializers.ValidationError('Offer details are available for Aircare only.')
        if any(key not in OFFER_DEFAULTS or not isinstance(text, str) or len(text) > 4000 for key, text in value.items()):
            raise serializers.ValidationError('Use the listed offer fields, at most 4000 characters each.')
        if value.get('performance_chart', '') not in ('', 'outlet'):
            raise serializers.ValidationError('Choose an available performance chart.')
        if sum(len(text) for text in value.values()) > 24000:
            raise serializers.ValidationError('Offer text exceeds the supported length.')
        return value

    def validate_enquiry_details(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('Expected enquiry classifications.')
        tenant = self.context.get('tenant') or getattr(self.instance, 'manufacturer', None)
        if value and (not tenant or tenant.slug != 'aircare'):
            raise serializers.ValidationError('These classifications are available for Aircare only.')
        return validate_details(value)

    def validate_items(self, items):
        if len(items) > 100:
            raise serializers.ValidationError('A document can contain at most 100 line items.')
        tenant = self.context.get('tenant') or getattr(self.instance, 'manufacturer', None)
        kind = getattr(self.instance, 'kind', 'enquiry')
        if not items and not (tenant and tenant.slug == 'aircare' and kind == 'enquiry'):
            raise serializers.ValidationError('Add at least one line item.')
        if (tenant and tenant.slug == 'aircare' and self.instance and items
                and not items[0].get('aircare_details')
                and self.instance.items.exclude(aircare_details={}).exists()):
            raise serializers.ValidationError('Reload the document to keep the saved Aircare rates and scope.')
        if len({bool(row.get('aircare_details')) for row in items}) > 1:
            raise serializers.ValidationError('Use one pricing method per document.')
        for position, row in enumerate(items, 1):
            item, route = row.get('item'), row['fulfilment_route']
            if item:
                if not tenant or item.manufacturer_id != tenant.pk or not item.active:
                    raise serializers.ValidationError('Choose an active item from this manufacturer.')
                unit = lambda value: {'SQM':'M2', 'LITRE':'L'}.get(value, value)
                if unit(row['unit']) != unit(item.unit):
                    raise serializers.ValidationError('Sales and master units must match; conversion is not automatic.')
                allowed = item.item_type == 'service' if route == 'service' else item.item_type != 'service' and item.supply_route in (['buy','mixed'] if route == 'purchased' else ['make','mixed'])
                if not allowed:
                    raise serializers.ValidationError('The fulfilment route must match the item master.')
            elif route != 'manufactured':
                if (tenant and tenant.slug == 'aircare' and kind in ('quotation', 'enquiry')
                        and row.get('aircare_details', {}).get('scope') == 'client'):
                    # No fulfilment is created for external work. The database permits
                    # only the default route without a master. Keep the selection for display.
                    row['aircare_details']['scope_route'] = route
                    row['fulfilment_route'] = 'manufactured'
                else:
                    raise serializers.ValidationError(
                        f'Item {position}: purchased goods and services require a linked master item. '
                        'Use Copy from master to select a matching item.')
        return items

    def validate_customer_gstin(self, value):
        value = value.upper().strip()
        if value and not re.fullmatch(r'[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]', value):
            raise serializers.ValidationError('Enter a valid 15-character GSTIN.')
        return value

    def validate_customer_phone(self, value):
        if value and not re.fullmatch(r'\+?[0-9 ()-]{7,25}', value):
            raise serializers.ValidationError('Enter a valid phone number.')
        return value

    def validate(self, attrs):
        current = self.instance
        document_date = attrs.get('document_date', current.document_date if current else None)
        for name in ['valid_until', 'requested_delivery', 'delivery_date']:
            value = attrs.get(name)
            if document_date and value and value < document_date:
                raise serializers.ValidationError({name: 'This date cannot be before the document date.'})
        return attrs
