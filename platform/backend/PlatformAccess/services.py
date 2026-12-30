import hashlib
import json
from decimal import Decimal
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, ValidationError
from core.models import Manufacturer, AccountSession
from .models import Entitlement, Invoice, Payment, Event, NumberSequence
from core.audit_remarks import audit_remark, require_manual_reason


class Conflict(APIException):
    status_code=409


def lock_tenant(tenant):
    return Manufacturer.objects.select_for_update().get(pk=tenant.pk)


def check_version(obj, version):
    if obj.version!=version:
        raise Conflict('This record changed. Reload before saving.')


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,cls=DjangoJSONEncoder).encode()).hexdigest()


def invoice_data(obj):
    return {'id':obj.pk,'reference':obj.reference,'description':obj.description,'status':obj.status,
        'due_at':obj.due_at,'amount':str(obj.amount),'paid_amount':str(obj.paid_amount),
        'outstanding':str(obj.amount-obj.paid_amount),'currency':obj.currency,'notes':obj.notes,'version':obj.version,
        'created_at':obj.created_at}


def policy_data(obj):
    return {'mode':obj.mode,'valid_from':obj.valid_from,'valid_until':obj.valid_until,
        'plan_name':obj.plan_name,'notes':obj.notes,'version':obj.version}


def event(tenant,actor,action,reason,snapshot,invoice=None):
    Event.objects.create(manufacturer=tenant,actor=actor,action=action,reason=reason,
        snapshot=json.loads(json.dumps(snapshot,cls=DjangoJSONEncoder)),invoice=invoice)


def revoke(tenant):
    # Platform administration stays available to resolve the access problem.
    from django.contrib.auth import get_user_model
    from django.utils import timezone
    from Identity.services import revoke_user_proofs
    from Identity.context import authentication_scope
    from Identity.models import Challenge
    ids=list(get_user_model().objects.filter(membership__manufacturer=tenant,is_superuser=False).values_list('pk',flat=True))
    revoke_user_proofs(ids)
    # Retain global platform login, but invalidate its explicitly scoped codes.
    with authentication_scope():
        Challenge.objects.filter(manufacturer=tenant,consumed_at__isnull=True).update(consumed_at=timezone.now())


@transaction.atomic
def set_policy(tenant,actor,data):
    lock_tenant(tenant)
    policy=Entitlement.objects.select_for_update().get(manufacturer=tenant)
    check_version(policy,data['version'])
    before=policy_data(policy)
    policy.mode=data['mode']
    policy.valid_from=data.get('valid_from')
    policy.valid_until=data.get('valid_until')
    policy.plan_name=data['plan_name']
    policy.notes=data['reason']
    policy.version+=1
    policy.save()
    event(tenant,actor,'access_changed',data['reason'],{'before':before,'after':policy_data(policy)})
    revoke(tenant)
    return policy


@transaction.atomic
def create_invoice(tenant,actor,data):
    lock_tenant(tenant)
    values=dict(data)
    key=values.pop('client_request_id')
    fingerprint=digest(values)
    existing=Invoice.objects.filter(manufacturer=tenant,client_request_id=key).first()
    if existing:
        if existing.request_hash!=fingerprint:raise Conflict('This request ID was already used for different invoice details.')
        return existing,False
    sequence,_=NumberSequence.objects.get_or_create(manufacturer=tenant)
    sequence.last_number+=1
    sequence.save()
    obj=Invoice.objects.create(manufacturer=tenant,created_by=actor,
        reference=f'SUB-{tenant.pk}-{sequence.last_number:06}',client_request_id=key,request_hash=fingerprint,**values)
    event(tenant,actor,'invoice_created','Subscription charge recorded as draft.',invoice_data(obj),obj)
    return obj,True


@transaction.atomic
def edit_invoice(tenant,actor,pk,data):
    lock_tenant(tenant)
    obj=get_object_or_404(Invoice.objects.select_for_update(),manufacturer=tenant,pk=pk)
    check_version(obj,data['version'])
    if obj.status!='draft':raise ValidationError({'status':'Issued terms are frozen. Correct settlements before voiding an incorrect invoice.'})
    before=invoice_data(obj)
    for key in ['description','due_at','amount','currency','notes']:setattr(obj,key,data[key])
    obj.version+=1
    obj.save()
    event(tenant,actor,'invoice_edited',audit_remark(data['reason']),{'before':before,'after':invoice_data(obj)},obj)
    return obj


@transaction.atomic
def invoice_action(tenant,actor,pk,data):
    lock_tenant(tenant)
    obj=get_object_or_404(Invoice.objects.select_for_update(),manufacturer=tenant,pk=pk)
    check_version(obj,data['version'])
    target='issued' if data['action']=='issue' else 'void'
    if obj.status==target:return obj
    if target=='issued' and obj.status!='draft':raise ValidationError({'status':'Only a draft invoice can be issued.'})
    if target=='void' and (obj.status not in ['draft','issued'] or obj.paid_amount):
        raise ValidationError({'status':'Reverse incorrect payment records before voiding. This does not refund money.'})
    obj.status=target
    obj.version+=1
    obj.save()
    event(tenant,actor,'invoice_'+target,data['reason'],invoice_data(obj),obj)
    revoke(tenant)
    return obj


@transaction.atomic
def record_payment(tenant,actor,pk,data):
    lock_tenant(tenant)
    obj=get_object_or_404(Invoice.objects.select_for_update(),manufacturer=tenant,pk=pk)
    values=dict(data)
    key=values.pop('client_request_id')
    version=values.pop('version')
    fingerprint=digest({'invoice':pk,**values})
    existing=Payment.objects.filter(manufacturer=tenant,client_request_id=key).first()
    if existing:
        if existing.request_hash!=fingerprint:raise Conflict('This request ID was already used for different settlement details.')
        return obj,existing,False
    check_version(obj,version)
    if obj.status!='issued':raise ValidationError({'status':'Issue the subscription invoice before recording a settlement.'})
    original=None
    if values['kind']=='reversal':
        original=get_object_or_404(Payment,manufacturer=tenant,invoice=obj,pk=values.pop('original'))
        if original.kind!='payment' or Payment.objects.filter(original=original).exists():
            raise ValidationError({'original':'Select an original payment that has not already been reversed.'})
        if values['amount']!=original.amount or values['occurred_at']<original.occurred_at:
            raise ValidationError({'amount':'Correction must reverse the full original amount and occur no earlier than the payment.'})
        obj.paid_amount-=original.amount
    else:
        values.pop('original',None)
        if values['amount']>obj.amount-obj.paid_amount:
            raise ValidationError({'amount':'Payment exceeds the outstanding invoice amount.'})
        obj.paid_amount+=values['amount']
    payment=Payment.objects.create(manufacturer=tenant,invoice=obj,actor=actor,original=original,
        client_request_id=key,request_hash=fingerprint,**values)
    obj.version+=1
    obj.save()
    event(tenant,actor,'payment_'+payment.kind,values['reason'],{'invoice':invoice_data(obj),
        'payment_id':payment.pk,'amount':str(payment.amount),'external_reference':payment.external_reference,
        'occurred_at':payment.occurred_at,'original_id':payment.original_id},obj)
    revoke(tenant)
    return obj,payment,True
