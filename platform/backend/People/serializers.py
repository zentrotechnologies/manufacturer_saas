import re
from rest_framework import serializers
from PlatformAccess.serializers import StrictInput
from core.serializers import AccountInput


class ProfileInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    employee_code=serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$',max_length=40)
    department=serializers.CharField(max_length=120)
    designation=serializers.CharField(max_length=120)
    work_location=serializers.CharField(max_length=200,allow_blank=True,required=False,default='')
    employment_type=serializers.ChoiceField(choices=['permanent','contract','apprentice','temporary'])
    joined_on=serializers.DateField(allow_null=True,required=False,default=None)
    notes=serializers.CharField(max_length=4000,allow_blank=True,required=False,default='')
    first_name=serializers.CharField(max_length=150,allow_blank=True)
    email=serializers.EmailField()
    mobile=serializers.CharField(max_length=32,allow_blank=True,required=False,default='')
    operator_password=serializers.CharField(write_only=True,trim_whitespace=False,required=False,allow_blank=True)
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')

    def validate_employee_code(self,value):return value.upper()

    def validate_mobile(self,value):
        value=re.sub(r'[ ()-]','',value)
        if value and not re.fullmatch(r'\+[1-9][0-9]{7,14}',value):
            raise serializers.ValidationError('Use +countrycode and 8–15 digits. No country code is assumed.')
        return value


class CreateInput(ProfileInput):
    version=None
    operator_password=None
    username=serializers.CharField(max_length=150)
    password=serializers.CharField(write_only=True,trim_whitespace=False)
    first_name=serializers.CharField(max_length=150)

    def validate(self,data):
        account=AccountInput(data={k:data[k] for k in ['username','email','password','first_name']})
        account.is_valid(raise_exception=True)
        return data


class ActionInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    action=serializers.ChoiceField(choices=['deactivate','reactivate'])
    reason=serializers.CharField(min_length=10,max_length=4000)
    operator_password=serializers.CharField(write_only=True,trim_whitespace=False)


class ManagersInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    managers=serializers.ListField(child=serializers.IntegerField(min_value=1),max_length=20)
    reason=serializers.CharField(max_length=4000,required=False,allow_blank=True,default='')
    def validate_managers(self,value):
        if len(value)!=len(set(value)):raise serializers.ValidationError('Choose each manager once.')
        return value


class ResetInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    new_password=serializers.CharField(write_only=True,trim_whitespace=False,max_length=128)
    confirm_password=serializers.CharField(write_only=True,trim_whitespace=False,max_length=128)
    operator_password=serializers.CharField(write_only=True,trim_whitespace=False)
    reason=serializers.CharField(min_length=10,max_length=4000)
    def validate(self,data):
        if data['new_password']!=data['confirm_password']:raise serializers.ValidationError({'confirm_password':'Passwords must match.'})
        return data
