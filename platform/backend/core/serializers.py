from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import serializers
from .models import Manufacturer
import re


class ManufacturerInput(serializers.ModelSerializer):
    address = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    class Meta:
        model = Manufacturer
        fields = ['name', 'slug', 'industry', 'website', 'active', 'legal_name',
                  'contact_email', 'contact_phone', 'address', 'gstin', 'primary_color', 'brand_tagline']

    def validate_primary_color(self, value):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
            raise serializers.ValidationError('Use a six-digit hex colour, such as #087f74.')
        channels = [int(value[i:i+2], 16) / 255 for i in (1, 3, 5)]
        channels = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in channels]
        luminance = sum(x * weight for x, weight in zip(channels, [.2126, .7152, .0722]))
        if 1.05 / (luminance + .05) < 4.5:
            raise serializers.ValidationError('Choose a darker colour so white button text stays readable.')
        return value.lower()

    def validate_gstin(self, value):
        value = value.strip().upper()
        if value and not re.fullmatch(r'[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]', value):
            raise serializers.ValidationError('Enter a valid 15-character GSTIN.')
        return value

    def validate_contact_phone(self, value):
        if value and not re.fullmatch(r'\+?[0-9 ()-]{7,25}', value):
            raise serializers.ValidationError('Enter a valid phone number, including country code if needed.')
        return value


class AccountInput(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=['admin', 'employee'], default='admin')

    def validate_username(self, value):
        try:
            get_user_model()._meta.get_field('username').run_validators(value)
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)
        return value

    def validate(self, attrs):
        User = get_user_model()
        if User.objects.filter(username__iexact=attrs['username']).exists():
            raise serializers.ValidationError({'username': 'This username already exists.'})
        if User.objects.filter(email__iexact=attrs['email']).exists():
            raise serializers.ValidationError({'email': 'This email already exists.'})
        if User.objects.filter(Q(username__iexact=attrs['email'])|Q(email__iexact=attrs['username'])).exists():
            raise serializers.ValidationError({'detail':'Username and email must not identify different existing accounts.'})
        user = User(username=attrs['username'], email=attrs['email'], first_name=attrs.get('first_name', ''))
        try:
            validate_password(attrs['password'], user=user)
        except ValidationError as error:
            raise serializers.ValidationError({'password': error.messages})
        return attrs

