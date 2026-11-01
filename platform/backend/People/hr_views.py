import hashlib
from django.db import transaction,IntegrityError
from django.shortcuts import get_object_or_404
from django.http import FileResponse
from django.core.files.storage import default_storage
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError
from rest_framework import serializers
from core.business_views import membership
from core.permissions import require_capability
from core.common import page
from core.uploads import stored_private_document
from . import hr_services as service,hr_serializers as inputs
from .models import Joining,JoiningFile,HREvent

class WorkforceAPI(GenericAPIView):
    def member(self):
        member=membership(self.request.user,self.kwargs['tenant']);require_capability(member,'people');return member
    def kind(self):
        kind=self.kwargs['kind']
        if kind not in service.MODELS:raise ValidationError('Unknown workforce register.')
        return kind
    def get(self,request,**kwargs):
        member=self.member();kind=self.kind();qs=service.scope(member,kind).order_by('-id');pk=kwargs.get('pk')
        if pk:return Response(service.record(get_object_or_404(qs,pk=pk)))
        if kind=='entries':
            if request.GET.get('run'):qs=qs.filter(run_id=serializers.IntegerField(min_value=1).run_validation(request.GET['run']))
            qs=qs.filter(included=True)
        if kind=='documents':
            if request.GET.get('joining'):qs=qs.filter(joining_id=serializers.IntegerField(min_value=1).run_validation(request.GET['joining']))
        status=request.GET.get('status','')
        if status and kind!='policies':qs=qs.filter(status=status) if kind!='entries' else qs
        search=request.GET.get('search','').strip()
        if len(search)>200:raise ValidationError('Search must be at most 200 characters.')
        if search:
            if kind=='policies':qs=qs.filter(name__icontains=search)
            elif kind in ['joining','corrections','entries']:qs=qs.filter(employee__user__first_name__icontains=search)
            elif kind=='documents':qs=qs.filter(category__icontains=search)
        return page(request,qs,service.record)
    @transaction.atomic
    def post(self,request,**kwargs):
        member=self.member();kind=self.kind();pk=kwargs.get('pk')
        if pk:
            form=inputs.ActionInput(data=request.data);form.is_valid(raise_exception=True);operation=lambda:service.act(member,kind,pk,form.validated_data)
        else:
            cls={'joining':inputs.JoiningInput,'corrections':inputs.CorrectionInput,'policies':inputs.PolicyInput,'payroll':inputs.RunInput}.get(kind)
            if cls is None:raise ValidationError('Use the specific document/entry endpoint.')
            form=cls(data=request.data);form.is_valid(raise_exception=True)
            function={'joining':service.save_joining,'corrections':service.correction,'policies':service.policy,'payroll':service.run}[kind]
            operation=lambda:function(member,dict(form.validated_data))
        try:
            with transaction.atomic():obj=operation()
        except IntegrityError:return Response({'detail':'A duplicate employee/day/month or database constraint prevented this operation. Refresh the register before retrying.'},status=409)
        return Response(service.record(obj),status=200 if pk else 201)
    @transaction.atomic
    def patch(self,request,pk,**kwargs):
        member=self.member()
        if self.kind()!='joining':raise ValidationError('Only joining drafts support PATCH.')
        form=inputs.JoiningInput(data=request.data);form.is_valid(raise_exception=True)
        return Response(service.record(service.save_joining(member,dict(form.validated_data),pk)))

class EntryAPI(WorkforceAPI):
    @transaction.atomic
    def post(self,request,pk,**kwargs):
        member=self.member();form=inputs.EntryInput(data=request.data);form.is_valid(raise_exception=True)
        return Response(service.record(service.entry(member,pk,dict(form.validated_data))))

class JoiningUploadAPI(WorkforceAPI):
    @transaction.atomic
    def post(self,request,pk,**kwargs):
        member=self.member();service.lock(member);obj=get_object_or_404(service.scope(member,'joining').select_for_update(),pk=pk)
        if obj.status!='draft':raise ValidationError('Completed joining records cannot receive more files.')
        if obj.documents.count()>=40:raise ValidationError('At most 40 retained documents per joining case.')
        if set(request.data)-{'file','category','version'}:raise ValidationError('Unknown upload fields.')
        version=serializers.IntegerField(min_value=0).run_validation(request.data.get('version'));service.version(obj,{'version':version})
        category=serializers.CharField(max_length=100).run_validation(request.data.get('category'))
        if category not in [x['evidence_category'] for x in obj.checklist if x['evidence_category']]:raise ValidationError('Choose a document category required by this checklist.')
        file=request.FILES.get('file')
        if not file:raise ValidationError('Choose a document first.')
        checksum=hashlib.sha256(file.read()).hexdigest();file.seek(0)
        values=stored_private_document(file,'employee_documents')
        with default_storage.open(values['file'],'rb') as stored:checksum=hashlib.sha256(stored.read()).hexdigest()
        doc=JoiningFile.objects.create(manufacturer=member.manufacturer,joining=obj,created_by=member.user,category=category,checksum=checksum,**values)
        obj.version+=1;obj.save();service.audit(member,'documents',doc,'uploaded','Employee joining document uploaded.');service.audit(member,'joining',obj,'document_added','Employee joining document uploaded.')
        return Response(service.record(doc),status=201)

class DocumentDownloadAPI(WorkforceAPI):
    def get(self,request,pk,**kwargs):
        member=self.member();doc=get_object_or_404(service.scope(member,'documents'),pk=pk)
        with doc.file.open('rb') as stored:
            if hashlib.sha256(stored.read()).hexdigest()!=doc.checksum:raise ValidationError('Document integrity check failed. Contact your administrator.')
        response=FileResponse(doc.file.open('rb'),content_type=doc.content_type,as_attachment=True,filename=doc.original_name)
        response['Cache-Control']='no-store';response['X-Content-Type-Options']='nosniff';return response

class WorkforceHistoryAPI(WorkforceAPI):
    def get(self,request,pk,**kwargs):
        member=self.member();kind=self.kind();get_object_or_404(service.scope(member,kind),pk=pk)
        return page(request,HREvent.objects.filter(manufacturer=member.manufacturer,kind=kind,record_id=pk).order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'reason':event.reason,'actor':event.actor.get_full_name() or event.actor.username,'created_at':event.created_at,'snapshot':event.snapshot})
