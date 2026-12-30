from rest_framework import serializers
from .validation import base_currency,financial_year


class ConfigurationInput(serializers.Serializer):
    active=serializers.BooleanField()
    version=serializers.IntegerField(min_value=0,max_value=2147483646,required=False)
    reason=serializers.CharField(min_length=10,max_length=2000)

    def to_internal_value(self,data):
        if not isinstance(data,dict):raise serializers.ValidationError({'detail':'Provide a JSON object.'})
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown accounting fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)


class BookInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    code=serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$',max_length=30)
    name=serializers.CharField(min_length=3,max_length=120)
    currency=serializers.CharField(default='INR')
    description=serializers.CharField(max_length=2000,allow_blank=True,default='')

    def validate_currency(self,value):return base_currency(value)


class YearInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    book_id=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    starts_on=serializers.CharField(max_length=10)
    ends_on=serializers.CharField(max_length=10)
    closed=serializers.BooleanField()

    def validate(self,values):
        values['starts_on'],values['ends_on']=financial_year(values['starts_on'],values['ends_on'])
        return values


class AccountInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    book_id=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    code=serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$',max_length=30)
    name=serializers.CharField(min_length=3,max_length=160)
    account_type=serializers.ChoiceField(choices=['asset','liability','equity','income','expense'])
    posting_allowed=serializers.BooleanField()
    description=serializers.CharField(max_length=2000,allow_blank=True,default='')
