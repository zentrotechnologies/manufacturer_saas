from core.permissions import require_capability, member_capabilities
import re
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from core.business_views import membership
from core.common import page
from PlatformAccess.serializers import StrictInput
from .models import Notice,Delivery,Preference,PreferenceEvent
from .worker import delivery_mode
from . import services


class PreferenceInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    email_enabled=serializers.BooleanField()
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')

class RetryInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    reason=serializers.CharField(min_length=10,max_length=2000)
    accept_duplicate_risk=serializers.BooleanField(default=False)

class Base(GenericAPIView):
    def member(self,admin=False):
        m=membership(self.request.user,self.kwargs['tenant'])
        require_capability(m, 'notifications', writing=admin)
        if admin and m.role!='admin':raise PermissionDenied('Manufacturer Admin required.')
        return m
    def data(self,cls):
        s=cls(data=self.request.data);s.is_valid(raise_exception=True);return dict(s.validated_data)

def delivery_record(obj):
    return {'id':obj.pk,'notice_id':obj.notice_id,'title':obj.notice.title,'recipient':obj.notice.recipient.user.first_name or obj.notice.recipient.user.username,
        'status':obj.status,'attempts':obj.attempts,'cycle_attempts':obj.cycle_attempts,'available_at':obj.available_at,
        'last_code':obj.last_code,'version':obj.version,'updated_at':obj.updated_at}

class InboxAPI(Base):
    def get(self,request,**kwargs):
        m=self.member();qs=Notice.objects.filter(manufacturer=m.manufacturer,recipient=m).order_by('-id')
        unread=qs.filter(read_at__isnull=True).count()
        if request.GET.get('unread')=='1':qs=qs.filter(read_at__isnull=True)
        if request.GET.get('search'):qs=qs.filter(title__icontains=request.GET['search'])
        result=page(request,qs,lambda n:{'id':n.pk,'title':n.title,'read_at':n.read_at,'created_at':n.created_at,'source_url':'/requests/?manufacturer='+m.manufacturer.slug+'&search='+next(iter(re.findall(r'REQ-\d+',n.title)),'')})
        result.data.update(unread_count=unread,can_manage=member_capabilities(m,'notifications')['manage'],email_mode=delivery_mode());return result

class ReadAPI(Base):
    @transaction.atomic
    def post(self,request,pk,**kwargs):
        m=self.member();obj=get_object_or_404(Notice.objects.select_for_update(),pk=pk,manufacturer=m.manufacturer,recipient=m)
        if not obj.read_at:obj.read_at=timezone.now();obj.save(update_fields=['read_at'])
        return Response({'id':obj.pk,'read_at':obj.read_at})

class PreferenceAPI(Base):
    def get(self,request,**kwargs):
        m=self.member();obj=Preference.objects.filter(recipient=m,manufacturer=m.manufacturer).first()
        return Response({'email_enabled':obj.email_enabled if obj else False,'version':obj.version if obj else 0,'email_mode':delivery_mode(),'email_available':bool(m.user.email.strip())})
    def patch(self,request,**kwargs):
        m=self.member();data=self.data(PreferenceInput);obj=services.preferences(m,data)
        return Response({'email_enabled':obj.email_enabled,'version':obj.version,'email_mode':delivery_mode()})

class PreferenceHistoryAPI(Base):
    def get(self,request,**kwargs):
        m=self.member();qs=PreferenceEvent.objects.filter(recipient=m,manufacturer=m.manufacturer).order_by('-id')
        return page(request,qs,lambda e:{'id':e.pk,'email_enabled':e.email_enabled,'version':e.version,'reason':e.reason,'created_at':e.created_at})

class QueueAPI(Base):
    def get(self,request,**kwargs):
        m=self.member(True);qs=Delivery.objects.filter(manufacturer=m.manufacturer).select_related('notice__recipient__user').order_by('-id')
        if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
        if request.GET.get('search'):qs=qs.filter(Q(notice__title__icontains=request.GET['search'])|Q(notice__recipient__user__username__icontains=request.GET['search']))
        result=page(request,qs,delivery_record);result.data['email_mode']=delivery_mode();return result

class RetryAPI(Base):
    def post(self,request,pk,**kwargs):
        m=self.member(True);get_object_or_404(Delivery,pk=pk,manufacturer=m.manufacturer);data=self.data(RetryInput)
        return Response(delivery_record(services.retry(m,pk,data)))

class DeliveryHistoryAPI(Base):
    def get(self,request,pk,**kwargs):
        m=self.member(True);obj=get_object_or_404(Delivery,pk=pk,manufacturer=m.manufacturer)
        return page(request,obj.history.select_related('actor').order_by('-id'),lambda a:{'id':a.pk,'action':a.action,'code':a.code,'actor':a.actor.username if a.actor else 'Background worker','reason':a.reason,'created_at':a.created_at})
