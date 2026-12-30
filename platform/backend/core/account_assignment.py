import json
from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry,ADDITION
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework import serializers
from PlatformAccess.serializers import StrictInput
from PlatformAccess.access import user_allowed
from .models import Manufacturer,Membership
from .views import configuration_only
from .common import page
from core.audit_remarks import audit_remark, require_manual_reason


class AssignmentInput(StrictInput):
    user=serializers.IntegerField(min_value=1)
    role=serializers.ChoiceField(choices=['admin','employee'])
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    operator_password=serializers.CharField(write_only=True,trim_whitespace=False)


class UnassignedAccountsAPI(GenericAPIView):
    def get(self,request):
        configuration_only(request)
        qs=get_user_model().objects.filter(membership__isnull=True,is_active=True,is_staff=False,is_superuser=False).order_by('username','id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(username__icontains=query)|Q(email__icontains=query)|Q(first_name__icontains=query))
        return page(request,qs,lambda u:{'id':u.pk,'username':u.username,'name':u.first_name,'email':u.email})


class AssignAccountAPI(GenericAPIView):
    serializer_class=AssignmentInput
    @transaction.atomic
    def post(self,request,tenant):
        configuration_only(request)
        data=AssignmentInput(data=request.data);data.is_valid(raise_exception=True);data=data.validated_data
        if not request.user.check_password(data['operator_password']):
            raise ValidationError({'operator_password':'Your current password is incorrect.'})
        manufacturer=get_object_or_404(Manufacturer.objects.select_for_update(),slug=tenant)
        user=get_object_or_404(get_user_model().objects.select_for_update(),pk=data['user'],is_active=True,is_staff=False,is_superuser=False)
        if Membership.objects.filter(user=user).exists():
            raise ValidationError({'user':'This account already has a membership. Use the appropriate manufacturer lifecycle controls; existing memberships cannot be reassigned here.'})
        member=Membership.objects.create(user=user,manufacturer=manufacturer,role=data['role'])
        LogEntry.objects.log_action(user_id=request.user.pk,content_type_id=ContentType.objects.get_for_model(Membership).pk,
            object_id=member.pk,object_repr=f'{user.username} → {manufacturer.name}',action_flag=ADDITION,
            change_message=json.dumps({'action':'existing_account_assigned','reason':audit_remark(data['reason']),'role':data['role']}))
        return Response({'membership_id':member.pk,'username':user.username,'role':member.role,
            'access_eligible':user_allowed(user,manufacturer.slug)},status=201)
