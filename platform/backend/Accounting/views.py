from core.permissions import require_capability
from django.db import IntegrityError,DatabaseError,transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError
from core.business_views import membership
from core.common import page
from . import services
from .serializers import BookInput,YearInput,AccountInput

INPUTS={'books':BookInput,'years':YearInput,'accounts':AccountInput}


class ConfigurationAPI(GenericAPIView):
    def member(self):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'accounting')
        return member

    def get(self,request,kind,pk=None,**kwargs):
        member=self.member();model=services.MODELS[kind]
        rows=model.objects.filter(manufacturer=member.manufacturer).order_by('-id')
        if pk is not None:return Response(services.record(get_object_or_404(rows,pk=pk)))
        active=request.GET.get('active','')
        if active not in ['','1','0']:raise ValidationError({'active':'Use 1, 0 or an empty filter.'})
        if active:rows=rows.filter(active=active=='1')
        flag='closed' if kind=='years' else 'posting_allowed' if kind=='accounts' else None
        if flag and flag in request.GET:
            value=request.GET[flag]
            if value not in ['0','1']:raise ValidationError({flag:'Use 1 or 0.'})
            rows=rows.filter(**{flag:value=='1'})
        if kind!='books' and request.GET.get('book'):
            value=request.GET['book']
            if len(value)>19 or not value.isascii() or not value.isdigit() or not 1<=int(value)<=9223372036854775807:raise ValidationError({'book':'Choose a valid book.'})
            rows=rows.filter(book_id=int(value))
        search=request.GET.get('search','')
        if len(search)>160:raise ValidationError({'search':'Use at most 160 characters.'})
        if search and kind!='years':rows=rows.filter(Q(name__icontains=search)|Q(code__icontains=search))
        return page(request,rows,services.record)

    def save(self,request,kind,pk=None):
        member=self.member();serializer=INPUTS[kind](data=request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():instance=services.save_configuration(member,kind,dict(serializer.validated_data),pk)
        except IntegrityError:return Response({'detail':'Duplicate configuration or a database constraint prevented this save. Check the code, book and financial year.'},status=409)
        except DatabaseError as error:
            if getattr(error.__cause__,'pgcode',None)!='P0001':raise
            return Response({'detail':'Accounting configuration failed a database guard. Refresh and check the values.'},status=409)
        return Response(services.record(instance),status=201 if pk is None else 200)

    def post(self,request,kind,**kwargs):return self.save(request,kind)
    def patch(self,request,kind,pk,**kwargs):return self.save(request,kind,pk)


class ConfigurationHistoryAPI(ConfigurationAPI):
    http_method_names=['get','head','options']

    def get(self,request,kind,pk,**kwargs):
        member=self.member();instance=get_object_or_404(services.MODELS[kind],pk=pk,manufacturer=member.manufacturer)
        return page(request,instance.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'version':event.version,'actor':event.actor.get_full_name() or event.actor.username,'reason':event.reason,'snapshot':event.snapshot,'created_at':event.created_at.isoformat()})
