from core.permissions import require_capability, member_capabilities
from django.db import transaction,IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from core.business_views import membership
from core.common import page
from core.models import Membership
from .models import Profile
from .serializers import CreateInput,ProfileInput,ActionInput,ManagersInput,ResetInput
from . import services


class PeopleAPI(GenericAPIView):
    def member(self,writing=False):
        actor=membership(self.request.user,self.kwargs['tenant'])
        require_capability(actor, 'people', writing=writing)
        if writing and actor.role!='admin':raise PermissionDenied('Manufacturer Admin required.')
        return actor

    def profiles(self,writing=False):
        member=self.member(writing)
        qs=Profile.objects.filter(manufacturer=member.manufacturer).select_related('membership__user','manufacturer')
        if member.role!='admin':
            qs=qs.filter(Q(membership=member)|Q(reporting_lines__manager=member,reporting_lines__active=True,membership__active=True)).distinct()
        return qs

    def profile(self,writing=False):return get_object_or_404(self.profiles(writing),pk=self.kwargs['pk'])

    def input(self,cls):
        serializer=cls(data=self.request.data);serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def save(self,operation):
        try:
            with transaction.atomic():obj=operation()
        except IntegrityError:
            return Response({'detail':'Employee code, username, email or mobile is already in use, or a database validation rejected this change. Reload and check the entered identities.'},status=409)
        return Response(services.record(obj,self.request.user))


class ProfilesAPI(PeopleAPI):
    def get(self,request,**kwargs):
        member=self.member();qs=self.profiles().order_by('membership__user__first_name','id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(employee_code__icontains=query)|Q(membership__user__username__icontains=query)|Q(membership__user__first_name__icontains=query)|Q(department__icontains=query))
        if request.GET.get('status') in ['active','inactive']:qs=qs.filter(membership__active=request.GET['status']=='active')
        result=page(request,qs,lambda p:services.record(p,request.user))
        result.data['can_manage']=member_capabilities(member,'people')['manage']
        return result

    def post(self,request,**kwargs):
        member=self.member(True);data=self.input(CreateInput)
        result=self.save(lambda:services.create(member.manufacturer,request.user,data))
        if result.status_code==200:result.status_code=201
        return result


class ProfileAPI(PeopleAPI):
    def get(self,request,**kwargs):return Response(services.record(self.profile(),request.user))
    def patch(self,request,**kwargs):
        obj=self.profile(True);data=self.input(ProfileInput)
        return self.save(lambda:services.edit(obj,request.user,data))


class LifecycleAPI(PeopleAPI):
    def post(self,request,**kwargs):
        obj=self.profile(True);data=self.input(ActionInput)
        return self.save(lambda:services.lifecycle(obj,request.user,data))


class ManagersAPI(PeopleAPI):
    def get(self,request,**kwargs):
        obj=self.profile()
        qs=obj.reporting_lines.select_related('manager__user','assigned_by').order_by('-id')
        if request.GET.get('active')=='1':qs=qs.filter(active=True)
        return page(request,qs,lambda r:{
            'id':r.pk,'membership_id':r.manager_id,'name':r.manager.user.first_name or r.manager.user.username,
            'username':r.manager.user.username,'active':r.active,'assigned_by':r.assigned_by.username,
            'available':r.active and r.manager.active and r.manager.user.is_active,
            'created_at':r.created_at,'ended_at':r.ended_at})
    def post(self,request,**kwargs):
        obj=self.profile(True);data=self.input(ManagersInput)
        return self.save(lambda:services.managers(obj,request.user,data))


class ManagerOptionsAPI(PeopleAPI):
    def get(self,request,**kwargs):
        member=self.member(True)
        qs=Membership.objects.filter(manufacturer=member.manufacturer,active=True,user__is_active=True).select_related('user').order_by('user__first_name','id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(user__first_name__icontains=query)|Q(user__username__icontains=query))
        return page(request,qs,lambda m:{'id':m.pk,'name':m.user.first_name or m.user.username,'username':m.user.username,'role':m.role})


class ResetAPI(PeopleAPI):
    def post(self,request,**kwargs):
        obj=self.profile(True);data=self.input(ResetInput)
        return self.save(lambda:services.reset_password(obj,request.user,data))


class HistoryAPI(PeopleAPI):
    def get(self,request,**kwargs):
        obj=self.profile()
        if obj.membership.user_id!=request.user.pk and self.member().role!='admin':
            raise PermissionDenied('Only the employee and Manufacturer Admin can read this private change history.')
        return page(request,obj.events.select_related('actor').order_by('-id'),lambda e:{'id':e.pk,'actor':e.actor.username,
            'action':e.action,'reason':e.reason,'snapshot':e.snapshot,'created_at':e.created_at})
