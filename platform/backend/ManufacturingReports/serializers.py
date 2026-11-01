from datetime import timedelta,date
from django.utils import timezone
from rest_framework import serializers
from PlatformAccess.serializers import StrictInput


class ReorderFilters(StrictInput):
    search=serializers.CharField(max_length=200,required=False,allow_blank=True,default='')
    item=serializers.IntegerField(min_value=1,required=False)
    page=serializers.IntegerField(min_value=1,required=False,default=1)
    page_size=serializers.ChoiceField(choices=[10,25,50],required=False,default=10)


class Filters(StrictInput):
    start=serializers.DateField(required=False)
    end=serializers.DateField(required=False)
    search=serializers.CharField(max_length=200,required=False,allow_blank=True,default='')
    item=serializers.IntegerField(min_value=1,required=False)
    location=serializers.IntegerField(min_value=1,required=False)
    balance=serializers.IntegerField(min_value=1,required=False)
    lot=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
    variance_only=serializers.BooleanField(required=False,default=False)
    page=serializers.IntegerField(min_value=1,required=False,default=1)
    page_size=serializers.ChoiceField(choices=[10,25,50],required=False,default=10)
    def validate(self,data):
        data.setdefault('end',timezone.localdate())
        if data['end']<date(1900,1,1) or data['end']>date(9998,12,31):
            raise serializers.ValidationError('Report dates must be between 1900-01-01 and 9998-12-31.')
        data.setdefault('start',max(date(1900,1,1),data['end']-timedelta(days=29)))
        if data['start']<date(1900,1,1) or data['end']>date(9998,12,31):
            raise serializers.ValidationError('Report dates must be between 1900-01-01 and 9998-12-31.')
        if data['end']<data['start'] or (data['end']-data['start']).days>3660:
            raise serializers.ValidationError({'end':'Choose an end on or after the start, with a range no longer than ten years.'})
        return data
