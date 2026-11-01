from core.permissions import require_capability
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from core.models import Manufacturer
from core.business_views import membership
from core.tenancy import set_context
from core.common import page
from .models import Entitlement, Invoice, Payment, Event
from .serializers import PolicyInput, InvoiceInput, InvoiceEditInput, InvoiceActionInput, PaymentInput
from .access import status
from . import services


class AccessAPI(GenericAPIView):
    def tenant(self, writing=False):
        user=self.request.user
        if user.is_superuser:
            set_context(user.pk)
            return get_object_or_404(Manufacturer,slug=self.kwargs['tenant'])
        if writing:raise PermissionDenied('Platform administrator required for subscription changes.')
        member=membership(user,self.kwargs['tenant'])
        require_capability(member, 'access')
        if member.role!='admin':raise PermissionDenied('Manufacturer Admin required to view subscription records.')
        return member.manufacturer

    def input(self,cls):
        data=cls(data=self.request.data)
        data.is_valid(raise_exception=True)
        return dict(data.validated_data)


class PolicyAPI(AccessAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant()
        policy=get_object_or_404(Entitlement,manufacturer=tenant)
        return Response({'manufacturer':{'id':tenant.pk,'name':tenant.name,'slug':tenant.slug,'active':tenant.active},
            **services.policy_data(policy),'effective_status':status(tenant),
            'can_manage':request.user.is_superuser,
            'local_pilot_notice':'Local pilot access is for development only. Configure real dates before production.' if policy.mode=='local_pilot' else ''})

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        tenant=self.tenant(True)
        obj=services.set_policy(tenant,request.user,self.input(PolicyInput))
        return Response({**services.policy_data(obj),'effective_status':status(tenant)})


class InvoicesAPI(AccessAPI):
    serializer_class=InvoiceInput

    def get(self,request,*args,**kwargs):
        qs=Invoice.objects.filter(manufacturer=self.tenant()).order_by('-id')
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(description__icontains=query))
        state=request.GET.get('status')
        if state:qs=qs.filter(status=state)
        return page(request,qs,services.invoice_data)

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        obj,created=services.create_invoice(self.tenant(True),request.user,self.input(InvoiceInput))
        return Response(services.invoice_data(obj),status=201 if created else 200)


class InvoiceAPI(AccessAPI):
    def get(self,request,*args,**kwargs):
        return Response(services.invoice_data(get_object_or_404(Invoice,manufacturer=self.tenant(),pk=kwargs['pk'])))

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        obj=services.edit_invoice(self.tenant(True),request.user,kwargs['pk'],self.input(InvoiceEditInput))
        return Response(services.invoice_data(obj))


class InvoiceActionAPI(AccessAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        obj=services.invoice_action(self.tenant(True),request.user,kwargs['pk'],self.input(InvoiceActionInput))
        return Response(services.invoice_data(obj))


def payment_data(obj):
    return {'id':obj.pk,'kind':obj.kind,'original_id':obj.original_id,'amount':str(obj.amount),
        'occurred_at':obj.occurred_at,'external_reference':obj.external_reference,'reason':obj.reason,
        'actor':obj.actor.username,'created_at':obj.created_at,'reversed':Payment.objects.filter(original=obj).exists()}


class PaymentsAPI(AccessAPI):
    serializer_class=PaymentInput

    def get(self,request,*args,**kwargs):
        obj=get_object_or_404(Invoice,manufacturer=self.tenant(),pk=kwargs['pk'])
        qs=obj.payments.select_related('actor').order_by('-id')
        if request.GET.get('unreversed')=='1':qs=qs.filter(kind='payment',reversal__isnull=True)
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(external_reference__icontains=query)
        return page(request,qs,payment_data)

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        obj,payment,created=services.record_payment(self.tenant(True),request.user,kwargs['pk'],self.input(PaymentInput))
        return Response({'invoice':services.invoice_data(obj),'payment':payment_data(payment)},status=201 if created else 200)


class HistoryAPI(AccessAPI):
    def get(self,request,*args,**kwargs):
        qs=Event.objects.filter(manufacturer=self.tenant()).select_related('actor','invoice').order_by('-id')
        if 'pk' in kwargs:
            get_object_or_404(Invoice,manufacturer_id=self.tenant().pk,pk=kwargs['pk'])
            qs=qs.filter(invoice_id=kwargs['pk'])
        return page(request,qs,lambda e:{'id':e.pk,'action':e.action,'actor':e.actor.username,'reason':e.reason,
            'created_at':e.created_at,'reference':e.invoice.reference if e.invoice else '', 'snapshot':e.snapshot})
