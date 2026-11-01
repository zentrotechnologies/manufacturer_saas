from core.permissions import require_capability
from django.db import IntegrityError,transaction,DatabaseError
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError
from core.business_views import membership
from core.common import page
from .models import Workplace
from .serializers import WorkplaceInput
from . import services
from . import punches
from .models import Punch
from .serializers import PunchInput
from . import reports


class Base(GenericAPIView):
    def member(self,admin=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'workplaces' if admin else 'attendance', writing=admin)
        if admin and member.role!='admin':raise PermissionDenied('Manufacturer Admin required.')
        return member

    def save(self,member,pk=None):
        serializer=WorkplaceInput(data=self.request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():site=services.save_workplace(member,dict(serializer.validated_data),pk)
        except IntegrityError:return Response({'detail':'A duplicate workplace or database validation prevented this save. Refresh and check the values.'},status=409)
        return Response(services.record(site),status=201 if pk is None else 200)


class WorkplacesAPI(Base):
    def get(self,request,**kwargs):
        member=self.member();sites=Workplace.objects.filter(manufacturer=member.manufacturer).order_by('name','pk')
        status=request.GET.get('active','')
        if status not in ['','1','0']:raise ValidationError({'active':'Use 1, 0 or an empty filter.'})
        if member.role!='admin' or status=='1':sites=sites.filter(active=True)
        elif status=='0':sites=sites.filter(active=False)
        if request.GET.get('search'):sites=sites.filter(name__icontains=request.GET['search'])
        return page(request,sites,lambda site:services.record(site,member.role=='admin'))

    def post(self,request,**kwargs):return self.save(self.member(True))


class WorkplaceAPI(Base):
    def get(self,request,pk,**kwargs):
        member=self.member();sites=Workplace.objects.filter(manufacturer=member.manufacturer)
        if member.role!='admin':sites=sites.filter(active=True)
        return Response(services.record(get_object_or_404(sites,pk=pk),member.role=='admin'))

    def patch(self,request,pk,**kwargs):return self.save(self.member(True),pk)


class WorkplaceHistoryAPI(Base):
    def get(self,request,pk,**kwargs):
        member=self.member(True);site=get_object_or_404(Workplace,pk=pk,manufacturer=member.manufacturer)
        return page(request,site.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'version':event.version,'actor':event.actor.get_full_name() or event.actor.username,'reason':event.reason,'snapshot':event.snapshot,'created_at':event.created_at.isoformat()})


class AttendanceStatusAPI(Base):
    def get(self,request,**kwargs):
        member=self.member();latest=Punch.objects.filter(employee=member).select_related('employee__user').order_by('-id').first()
        correction=punches.approved_correction(latest) if latest and latest.kind=='in' else None
        return Response({'open':bool(latest and latest.kind=='in' and not correction),'latest':punches.record(latest) if latest else None,'correction':{'id':correction.pk,'departure':correction.departure.isoformat()} if correction else None})


class PunchesAPI(Base):
    def get(self,request,**kwargs):
        return page(request,reports.attendance_rows(self.member(),request),punches.record)

    def post(self,request,**kwargs):
        member=self.member();serializer=PunchInput(data=request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():punch,created=punches.submit(member,dict(serializer.validated_data))
        except IntegrityError:return Response({'detail':'Attendance state changed or failed database validation. Refresh and retry the same request if its outcome is unknown.'},status=409)
        except DatabaseError as error:
            if getattr(error.__cause__,'pgcode',None)!='P0001':raise
            return Response({'detail':'Attendance evidence or state failed a database guard. Refresh your status and obtain a fresh position.'},status=409)
        return Response(punches.record(punch),status=201 if created else 200)


class AttendanceSessionsAPI(Base):
    def get(self,request,**kwargs):
        rows=reports.sessions(reports.attendance_rows(self.member(),request))
        return page(request,rows,reports.session_record)
