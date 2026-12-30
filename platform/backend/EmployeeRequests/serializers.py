from rest_framework import serializers
from PlatformAccess.serializers import StrictInput


class TypeInput(StrictInput):
    name=serializers.CharField(max_length=120)
    instructions=serializers.CharField(min_length=10,max_length=4000)
    dates_required=serializers.BooleanField()
    active=serializers.BooleanField()
    version=serializers.IntegerField(min_value=0,required=False)
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')


class RequestInput(StrictInput):
    request_type=serializers.IntegerField(min_value=1)
    subject=serializers.CharField(min_length=5,max_length=200)
    details=serializers.CharField(min_length=20,max_length=8000)
    start_date=serializers.DateField(allow_null=True,required=False,default=None)
    end_date=serializers.DateField(allow_null=True,required=False,default=None)
    version=serializers.IntegerField(min_value=0,required=False)
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')
    def validate(self,data):
        start,end=data['start_date'],data['end_date']
        if bool(start)!=bool(end) or (start and end<start):
            raise serializers.ValidationError({'end_date':'Provide both dates with the end on or after the start, or leave both blank.'})
        return data


class ActionInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    action=serializers.ChoiceField(choices=['submit','withdraw','reopen','approve','reject'])
    reason=serializers.CharField(min_length=10,max_length=4000)
