import re
from decimal import Decimal
from rest_framework import serializers
from .models import Document


class LineInput(serializers.Serializer):
    description = serializers.CharField(max_length=1000)
    specifications = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    hsn_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    unit = serializers.ChoiceField(choices=['NOS', 'SET', 'KG', 'G', 'TON', 'M', 'MM', 'M2', 'M3', 'L', 'SQM', 'LITRE', 'HOUR'])
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal('.001'))
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, default=0)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0)
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0)


class DocumentInput(serializers.ModelSerializer):
    items = LineInput(many=True, allow_empty=False)
    currency = serializers.ChoiceField(choices=['INR', 'USD', 'EUR', 'GBP'], default='INR')
    enquiry_channel = serializers.ChoiceField(choices=['direct', 'email', 'phone', 'website', 'referral'], default='direct')
    freight_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, default=0)

    class Meta:
        model = Document
        fields = ['customer_name', 'contact_person', 'customer_email', 'customer_phone', 'customer_gstin',
            'billing_address', 'shipping_address', 'subject', 'document_date', 'enquiry_channel', 'currency',
            'requested_delivery', 'valid_until', 'delivery_date', 'customer_po', 'customer_po_date',
            'payment_terms', 'delivery_terms', 'warranty_terms', 'notes', 'freight_amount', 'items']
        extra_kwargs = {name: {'max_length': 4000} for name in ['billing_address', 'shipping_address', 'payment_terms', 'delivery_terms', 'warranty_terms', 'notes']}

    def validate_items(self, items):
        if len(items) > 100:
            raise serializers.ValidationError('A document can contain at most 100 line items.')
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
