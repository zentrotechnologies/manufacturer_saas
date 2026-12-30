from rest_framework import serializers
from People.attendance_validation import workplace_geometry


class WorkplaceInput(serializers.Serializer):
    name=serializers.CharField(min_length=3,max_length=120)
    address=serializers.CharField(max_length=2000)
    latitude=serializers.DecimalField(max_digits=9,decimal_places=6,min_value=-90,max_value=90)
    longitude=serializers.DecimalField(max_digits=10,decimal_places=6,min_value=-180,max_value=180)
    radius_metres=serializers.DecimalField(max_digits=8,decimal_places=2,min_value=1,max_value=50000)
    maximum_accuracy_metres=serializers.DecimalField(max_digits=7,decimal_places=2,min_value=1,max_value=5000)
    active=serializers.BooleanField()
    version=serializers.IntegerField(min_value=0,required=False)
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')

    def to_internal_value(self,data):
        if not isinstance(data,dict):raise serializers.ValidationError({'detail':'Provide a JSON object.'})
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown workplace fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)

    def validate(self,data):
        workplace_geometry(data['latitude'],data['longitude'],data['radius_metres'],data['maximum_accuracy_metres'])
        return data


class PunchInput(serializers.Serializer):
    kind=serializers.ChoiceField(choices=['in','out'])
    workplace=serializers.IntegerField(min_value=1)
    client_request_id=serializers.UUIDField()
    latitude=serializers.DecimalField(max_digits=9,decimal_places=6,min_value=-90,max_value=90)
    longitude=serializers.DecimalField(max_digits=10,decimal_places=6,min_value=-180,max_value=180)
    accuracy_metres=serializers.DecimalField(max_digits=7,decimal_places=2,min_value=0,max_value=5000)
    captured_at=serializers.CharField(max_length=60)

    def to_internal_value(self,data):
        if not isinstance(data,dict):raise serializers.ValidationError({'detail':'Provide a JSON object.'})
        unknown=set(data)-set(self.fields)
        if unknown:raise serializers.ValidationError({'detail':'Unknown attendance fields: '+', '.join(sorted(unknown))})
        return super().to_internal_value(data)
