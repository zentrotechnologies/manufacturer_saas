from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from .views import TenantAPI
from .models import Document,QuotationEmail
from . import emailing
from core.common import page

class QuotationEmailAPI(TenantAPI):
    def get(self,request,pk,**kwargs):
        tenant=self.tenant();document=get_object_or_404(Document,manufacturer=tenant,pk=pk,kind='quotation')
        response=page(request,QuotationEmail.objects.filter(document=document,manufacturer=tenant).order_by('-id'),emailing.record)
        response.data['email_mode']=emailing.mode();return response
    @transaction.atomic
    def post(self,request,pk,**kwargs):
        from core.business_views import membership
        self.tenant(writing=True);member=membership(request.user,kwargs['tenant'])
        form=emailing.EmailInput(data=request.data);form.is_valid(raise_exception=True)
        return Response(emailing.record(emailing.queue(member,pk,dict(form.validated_data))),status=202)
