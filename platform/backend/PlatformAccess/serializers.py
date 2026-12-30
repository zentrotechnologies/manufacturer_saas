from django.utils import timezone
from decimal import Decimal
from collections.abc import Mapping
from rest_framework import serializers


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({'detail': 'Submit a JSON object with named fields.'})
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({'detail': 'Unknown fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)


class PolicyInput(StrictInput):
    version = serializers.IntegerField(min_value=0)
    mode = serializers.ChoiceField(choices=['active','suspended','setup_required'])
    valid_from = serializers.DateTimeField(required=False,allow_null=True)
    valid_until = serializers.DateTimeField(required=False,allow_null=True)
    plan_name = serializers.CharField(max_length=150,allow_blank=True,required=False,default='')
    reason = serializers.CharField(min_length=10,max_length=4000)

    def validate(self, data):
        start,end=data.get('valid_from'),data.get('valid_until')
        if (start is None)!=(end is None) or (start and end<=start):
            raise serializers.ValidationError({'valid_until':'Provide both dates with the end after the start.'})
        if data['mode']=='active' and (not start or not end or not data['plan_name']):
            raise serializers.ValidationError({'detail':'Active access requires a plan name and explicit start and end dates.'})
        return data


class InvoiceInput(StrictInput):
    description=serializers.CharField(min_length=5,max_length=500)
    due_at=serializers.DateTimeField()
    amount=serializers.DecimalField(max_digits=14,decimal_places=2,min_value=Decimal('0.01'))
    currency=serializers.ChoiceField(choices=['INR','USD','EUR','GBP'])
    notes=serializers.CharField(max_length=4000,allow_blank=True,required=False,default='')
    client_request_id=serializers.UUIDField()


class InvoiceEditInput(InvoiceInput):
    client_request_id=None
    version=serializers.IntegerField(min_value=0)
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')


class InvoiceActionInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    action=serializers.ChoiceField(choices=['issue','void'])
    reason=serializers.CharField(min_length=10,max_length=4000)


class PaymentInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    client_request_id=serializers.UUIDField()
    kind=serializers.ChoiceField(choices=['payment','reversal'])
    original=serializers.IntegerField(min_value=1,required=False,allow_null=True)
    amount=serializers.DecimalField(max_digits=14,decimal_places=2,min_value=Decimal('0.01'))
    occurred_at=serializers.DateTimeField()
    external_reference=serializers.CharField(min_length=3,max_length=200)
    reason=serializers.CharField(min_length=10,max_length=4000)

    def validate(self,data):
        if data['occurred_at']>timezone.now():
            raise serializers.ValidationError({'occurred_at':'Settlement time cannot be in the future.'})
        if (data['kind']=='reversal') != bool(data.get('original')):
            raise serializers.ValidationError({'original':'A correction must identify its original payment; a new payment must not.'})
        return data
