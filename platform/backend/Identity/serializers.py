import re
from rest_framework import serializers
from PlatformAccess.serializers import StrictInput


class ChallengeInput(StrictInput):
    identifier=serializers.CharField(max_length=254)
    purpose=serializers.ChoiceField(choices=['login','recovery'])
    manufacturer=serializers.SlugField(max_length=50,required=False,allow_blank=True,default='')


class VerifyInput(StrictInput):
    next=serializers.CharField(max_length=2048,required=False,allow_blank=True,trim_whitespace=False,default='')
    challenge=serializers.UUIDField()
    purpose=serializers.ChoiceField(choices=['login','recovery'])
    code=serializers.CharField(min_length=6,max_length=6,trim_whitespace=True)
    new_password=serializers.CharField(max_length=128,trim_whitespace=False,write_only=True,required=False)
    confirm_password=serializers.CharField(max_length=128,trim_whitespace=False,write_only=True,required=False)

    def validate_code(self,value):
        if not re.fullmatch(r'[0-9]{6}',value):raise serializers.ValidationError('Enter the six-digit email code.')
        return value

    def validate(self,data):
        if data['purpose']=='recovery':
            if not data.get('new_password') or data.get('new_password')!=data.get('confirm_password'):
                raise serializers.ValidationError({'confirm_password':'Enter the same new password in both fields.'})
        elif 'new_password' in data or 'confirm_password' in data:
            raise serializers.ValidationError({'detail':'Do not submit passwords for email-code sign-in.'})
        return data
