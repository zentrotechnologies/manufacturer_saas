from core.permissions import require_capability, member_capabilities
from django.db import IntegrityError,transaction
from django.db.models import Q,F
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from core.business_views import membership
from core.common import page
from .models import RequestType,Request
from .serializers import TypeInput,RequestInput,ActionInput
from . import services


class Base(GenericAPIView):
    def member(self,admin=False):
        m=membership(self.request.user,self.kwargs['tenant'])
        require_capability(m, 'requests', writing=admin)
        if admin and m.role!='admin':raise PermissionDenied('Manufacturer Admin required.')
        return m
    def data(self,cls):
        s=cls(data=self.request.data);s.is_valid(raise_exception=True);return dict(s.validated_data)
    def requests(self,m):
        qs=Request.objects.filter(manufacturer=m.manufacturer).select_related('employee__user','request_type')
        if m.role!='admin':qs=qs.filter(Q(employee=m)|Q(approvers__manager=m,approvers__revision=F('revision'))&~Q(status='draft')).distinct()
        return qs
    def save(self,operation,serializer,status=200):
        try:
            with transaction.atomic():obj=operation()
        except IntegrityError:return Response({'detail':'A duplicate or database validation prevented this change. Refresh the record and check the entered values.'},status=409)
        return Response(serializer(obj),status=status)


class TypesAPI(Base):
    def get(self,request,**kwargs):
        m=self.member();qs=RequestType.objects.filter(manufacturer=m.manufacturer).order_by('name','id')
        if request.GET.get('active')=='1':qs=qs.filter(active=True)
        if request.GET.get('search'):qs=qs.filter(name__icontains=request.GET['search'])
        return page(request,qs,services.type_record)
    def post(self,request,**kwargs):
        m=self.member(True);data=self.data(TypeInput)
        return self.save(lambda:services.save_type(m,data),services.type_record,201)


class TypeAPI(Base):
    def patch(self,request,pk,**kwargs):
        m=self.member(True);data=self.data(TypeInput)
        return self.save(lambda:services.save_type(m,data,pk),services.type_record)


class TypeHistoryAPI(Base):
    def get(self,request,pk,**kwargs):
        m=self.member(True);obj=get_object_or_404(RequestType,pk=pk,manufacturer=m.manufacturer)
        return page(request,obj.events.select_related('actor').order_by('-id'),lambda e:{'id':e.pk,'actor':e.actor.username,'reason':e.reason,'snapshot':e.snapshot,'created_at':e.created_at})


class RequestsAPI(Base):
    def get(self,request,**kwargs):
        m=self.member();qs=self.requests(m).order_by('-id')
        query=request.GET.get('search','').strip()
        if query:
            term=Q(subject__icontains=query)|Q(employee__user__username__icontains=query)|Q(request_type__name__icontains=query)
            reference=query.upper().removeprefix('REQ-')
            if reference.isascii() and reference.isdigit() and len(reference)<=18:term|=Q(pk=int(reference))
            qs=qs.filter(term)
        if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
        if request.GET.get('scope')=='own':qs=qs.filter(employee=m)
        elif request.GET.get('scope')=='inbox':qs=qs.filter(status='submitted',approvers__manager=m,approvers__revision=F('revision'),employee__employee_profile__reporting_lines__manager=m,employee__employee_profile__reporting_lines__active=True).exclude(employee=m).distinct()
        result=page(request,qs,lambda o:services.record(o,m));result.data['can_configure']=member_capabilities(m,'requests')['manage'];return result
    def post(self,request,**kwargs):
        m=self.member();data=self.data(RequestInput)
        return self.save(lambda:services.save_request(m,data),lambda o:services.record(o,m),201)


class RequestAPI(Base):
    def get(self,request,pk,**kwargs):
        m=self.member();return Response(services.record(get_object_or_404(self.requests(m),pk=pk),m))
    def patch(self,request,pk,**kwargs):
        m=self.member();get_object_or_404(self.requests(m),pk=pk);data=self.data(RequestInput)
        return self.save(lambda:services.save_request(m,data,pk),lambda o:services.record(o,m))


class ActionAPI(Base):
    def post(self,request,pk,**kwargs):
        m=self.member();get_object_or_404(self.requests(m),pk=pk);data=self.data(ActionInput)
        return self.save(lambda:services.act(m,pk,data),lambda o:services.record(o,m))


class HistoryAPI(Base):
    def get(self,request,pk,**kwargs):
        m=self.member();obj=get_object_or_404(self.requests(m),pk=pk)
        qs=obj.events.select_related('actor').order_by('-id')
        if m.role!='admin' and obj.employee_id!=m.pk:qs=qs.filter(revision=obj.revision).exclude(action__in=['created','updated','reopen'])
        return page(request,qs,lambda e:{'id':e.pk,'revision':e.revision,'actor':e.actor.username,'action':e.action,'reason':e.reason,'snapshot':e.snapshot,'created_at':e.created_at})


class ApproversAPI(Base):
    def get(self,request,pk,**kwargs):
        m=self.member();obj=get_object_or_404(self.requests(m),pk=pk)
        qs=obj.approvers.select_related('manager__user').order_by('-revision','id')
        if m.role!='admin' and obj.employee_id!=m.pk:qs=qs.filter(revision=obj.revision)
        return page(request,qs,lambda a:{'id':a.pk,'revision':a.revision,'identity':a.identity,
            'currently_assigned':a.manager.active and a.manager.user.is_active and services.ReportingLine.objects.filter(employee__membership_id=obj.employee_id,manager=a.manager,active=True).exists()})
