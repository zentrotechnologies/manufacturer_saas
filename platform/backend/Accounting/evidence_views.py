from django.db import transaction,IntegrityError,DatabaseError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser,FormParser
from pathlib import PurePosixPath
from core.common import page
from .views import ConfigurationAPI
from .models import Journal
from . import evidence


class EvidenceAPI(ConfigurationAPI):
    http_method_names=['get','post','head','options']
    parser_classes=[MultiPartParser,FormParser]

    def get(self,request,pk,**kwargs):
        member=self.member();journal=get_object_or_404(Journal,pk=pk,manufacturer=member.manufacturer)
        rows=evidence.rows().filter(journal=journal,manufacturer=member.manufacturer).order_by('-id')
        state=request.GET.get('state','')
        if state not in ['','active','withdrawn']:raise ValidationError({'state':'Choose active, withdrawn or all.'})
        if state:rows=rows.filter(withdrawal__isnull=state=='active')
        return page(request,rows,evidence.record)

    def post(self,request,pk,**kwargs):
        member=self.member()
        if len(request.FILES.getlist('file'))!=1:raise ValidationError({'file':'Choose exactly one supporting document per upload.'})
        serializer=evidence.EvidenceInput(data=request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():document,created=evidence.upload(member,pk,dict(serializer.validated_data))
        except IntegrityError:return Response({'detail':'A duplicate document or database constraint prevented this upload. Refresh the evidence register.'},status=409)
        except DatabaseError as error:
            if getattr(error.__cause__,'pgcode',None)!='P0001':raise
            return Response({'detail':'Supporting-document metadata failed a database guard. Refresh the journal.'},status=409)
        return Response({'document':evidence.record(document),'replayed':not created},status=201 if created else 200)


class EvidenceDownloadAPI(ConfigurationAPI):
    http_method_names=['get','head','options']

    def get(self,request,pk,document,**kwargs):
        member=self.member();item=get_object_or_404(evidence.rows(),pk=document,journal_id=pk,manufacturer=member.manufacturer)
        filename=PurePosixPath(item.original_name).stem+('.pdf' if item.content_type=='application/pdf' else '.png')
        response=FileResponse(evidence.verified_content(item),as_attachment=True,filename=filename,content_type=item.content_type)
        response['X-Content-Type-Options']='nosniff';response['Cache-Control']='private, no-store'
        response['X-Document-SHA256']=item.sha256
        return response


class EvidenceWithdrawAPI(ConfigurationAPI):
    http_method_names=['post','options']

    def post(self,request,pk,document,**kwargs):
        member=self.member();serializer=evidence.WithdrawalInput(data=request.data);serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():item,created=evidence.withdraw(member,pk,document,dict(serializer.validated_data))
        except IntegrityError:return Response({'detail':'The document state changed. Refresh its evidence register.'},status=409)
        except DatabaseError as error:
            if getattr(error.__cause__,'pgcode',None)!='P0001':raise
            return Response({'detail':'Document withdrawal failed a database guard. Refresh the journal.'},status=409)
        return Response({'document':evidence.record(item),'replayed':not created})
