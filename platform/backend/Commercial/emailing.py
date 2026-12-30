from decimal import Decimal
"""Durable quotation outbox. Transport ambiguity is never blindly retried."""
import json,uuid
from datetime import timedelta
from email.utils import formataddr
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import escape
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from core.permissions import require_capability
from core.business_views import membership
from core.tenancy import tenant_scope
from core.models import Membership
from Notifications.context import worker_scope
from PlatformAccess.serializers import StrictInput
from PlatformAccess.services import Conflict
from PlatformAccess.access import allowed
from .models import Document,QuotationEmail,QuotationEmailEvent
from .serializers import DocumentInput
from . import services

class EmailInput(StrictInput):
    client_request_id=serializers.UUIDField()
    version=serializers.IntegerField(min_value=0)
    reason=serializers.CharField(min_length=10,max_length=1000)
    resend=serializers.BooleanField(default=False)

def mode():
    if not getattr(settings,'QUOTATION_EMAIL_ENABLED',False):return 'disabled'
    if settings.DEBUG and settings.EMAIL_BACKEND in ['django.core.mail.backends.filebased.EmailBackend','django.core.mail.backends.locmem.EmailBackend']:return 'local_test'
    if settings.EMAIL_BACKEND=='django.core.mail.backends.smtp.EmailBackend' and settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL and '@localhost' not in settings.DEFAULT_FROM_EMAIL and settings.EMAIL_USE_TLS!=settings.EMAIL_USE_SSL:return 'smtp'
    return 'unconfigured'

def record(obj):return {'id':obj.pk,'recipient':obj.recipient,'subject':obj.subject,'source_version':obj.source_version,'status':obj.status,'reason':obj.reason,'created_at':obj.created_at,'sent_at':obj.sent_at}
def audit(obj,action):QuotationEmailEvent.objects.create(manufacturer_id=obj.manufacturer_id,delivery=obj,action=action)
@transaction.atomic
def queue(member,pk,data):
    require_capability(member,'commercial',writing=True)
    document=get_object_or_404(Document.objects.select_for_update(),manufacturer=member.manufacturer,pk=pk,kind='quotation')
    previous=QuotationEmail.objects.filter(manufacturer=member.manufacturer,requested_by=member.user,client_request_id=data['client_request_id']).first()
    if previous:
        if previous.document_id!=document.pk or previous.source_version!=data['version'] or previous.reason!=data['reason']:raise Conflict('This request ID belongs to a different email request.')
        return previous
    if mode() not in ['smtp','local_test']:raise ValidationError('Quotation email is not enabled/configured. Ask the administrator to configure SMTP or explicitly enable local-test delivery.')
    if document.status not in ['approved','issued'] or not document.valid_until or document.valid_until<timezone.localdate():raise ValidationError('Only a current approved or issued quotation can be emailed.')
    if document.version!=data['version']:raise Conflict('The quotation changed. Refresh before sending.')
    address=serializers.EmailField().run_validation(document.customer_email)
    deliveries=document.email_deliveries.all()
    if deliveries.filter(status__in=['pending','processing']).exists():raise Conflict('An email is already queued or processing. Check delivery history before resending.')
    if deliveries.exists() and not data['resend']:raise ValidationError('Use explicit resend and explain the reason. Check uncertain outcomes with the recipient first.')
    snapshot=json.loads(json.dumps({'document':DocumentInput(document).data,'reference':document.reference,'revision':document.revision_number,'total':document.total_amount,'subtotal':document.subtotal,'tax':document.tax_amount,'discount':document.discount_amount,'company':{'name':document.manufacturer.name,'legal_name':document.manufacturer.legal_name,'address':document.manufacturer.address,'gstin':document.manufacturer.gstin,'email':document.manufacturer.contact_email,'phone':document.manufacturer.contact_phone,'colour':document.manufacturer.primary_color,'slug':document.manufacturer.slug}},cls=DjangoJSONEncoder))
    obj=QuotationEmail.objects.create(manufacturer=member.manufacturer,document=document,requested_by=member.user,client_request_id=data['client_request_id'],source_version=document.version,recipient=address,subject=f'{document.manufacturer.name} quotation {document.reference}'[:250],snapshot=snapshot,reason=data['reason'])
    audit(obj,'queued');services.event(document,member.user,'email_queued',document.status,data['reason']);return obj

def render(obj):
    s=obj.snapshot;d=s['document'];c=s['company'];cell=lambda value:escape(str('' if value is None else value))
    aircare=c.get('slug')=='aircare'
    extras = ''.join(f'<br>{label} (included in subtotal): {cell(sum(Decimal(str(item.get(key) or 0)) for item in d["items"]))}' for key, label in [('supply', 'Supply'), ('installation', 'Installation')]) if aircare else ''
    extra_headers='<th>Supply</th><th>Installation</th>' if aircare else ''
    rows=''.join('<tr>'+''.join(f'<td style="padding:8px;border:1px solid #ddd">{cell(value)}</td>' for value in [i['description'],i.get('specifications',''),i['quantity'],i['unit'],i['unit_price'],*([i.get('supply'),i.get('installation')] if aircare else []),i['discount_percent'],i['tax_percent']])+'</tr>' for i in d['items'])
    headers = f'<th>Item</th><th>Specification</th><th>Quantity</th><th>Unit</th><th>Rate</th>{extra_headers}<th>Discount %</th><th>Tax %</th>'
    if aircare and d['items'] and d['items'][0].get('aircare_details'):
        from .aircare_pricing import offer_rows, summary
        labels, data, _ = offer_rows(d['items'], lambda v: f'{Decimal(str(v)):.2f}')
        headers = ''.join(f'<th>{cell(label)}</th>' for label in labels)
        rows = ''.join('<tr>' + ''.join(f'<td>{cell(value)}</td>' for value in row) + '</tr>' for row in data)
        extras = ''.join(f'<br>{cell(label)}: Supply {a:.2f}, I &amp; C {b:.2f}' for label, (a, b) in summary(d['items']))
    html=f'<html><body style="font-family:Arial,sans-serif;color:#17314e"><h1>{cell(c["legal_name"] or c["name"])}</h1><p>{cell(c["address"])}<br>GSTIN {cell(c["gstin"])}</p><h2>Quotation {cell(s["reference"])}</h2><p>Revision {cell(s["revision"])} · Date {cell(d["document_date"])} · Valid until {cell(d["valid_until"])}</p><h3>{cell(d["subject"])}</h3><p>{'Bill to' if aircare else 'To'}: {cell(d["customer_name"])}<br>{cell(d["billing_address"])}</p>{('<p>Ship to: '+cell(d['shipping_address'])+'</p>') if aircare else ''}<table style="border-collapse:collapse"><thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table><p>Subtotal: {cell(s["subtotal"])}{extras}<br>Discount: {cell(s["discount"])}<br>Tax: {cell(s["tax"])}<br>Freight/other: {cell(d["freight_amount"])}<br><strong>Total: {cell(d["currency"])} {cell(s["total"])}</strong></p>'+''.join(f'<h3>{cell(label)}</h3><p style="white-space:pre-line">{cell(d[field])}</p>' for field,label in [('payment_terms','Payment terms'),('delivery_terms','Delivery terms'),('warranty_terms','Warranty'),('notes','Notes')] if not (aircare and field=='notes'))+f'<p>Contact {cell(c["email"])} · {cell(c["phone"])}</p></body></html>'
    text=f'{c["name"]} — quotation {s["reference"]}, revision {s["revision"]}\n{d["subject"]}\nTotal {d["currency"]} {s["total"]}\nValid until {d["valid_until"]}\nThe complete quotation is included in the HTML message and printable attachment.'
    return text,html

def drain(limit=10):
    delivery_mode=mode()
    if delivery_mode not in ['smtp','local_test']:return {'mode':delivery_mode,'processed':0}
    processed=0
    for _ in range(min(50,max(1,int(limit)))):
        with worker_scope():
            for stale in QuotationEmail.objects.select_for_update(skip_locked=True).filter(status='processing',lease_until__lt=timezone.now()):
                stale.status='uncertain';stale.lease=None;stale.lease_until=None;stale.version+=1;stale.save();audit(stale,'lease_expired')
            obj=QuotationEmail.objects.select_for_update(skip_locked=True).filter(status='pending').order_by('id').first()
            if not obj:break
            obj.status='processing';obj.lease=uuid.uuid4();obj.lease_until=timezone.now()+timedelta(minutes=3);obj.version+=1;obj.save();audit(obj,'claimed');pk=obj.pk;lease=obj.lease
        outcome='uncertain'
        try:
            with worker_scope():obj=QuotationEmail.objects.select_related('manufacturer','requested_by').get(pk=pk,lease=lease)
            with tenant_scope(obj.requested_by_id,obj.manufacturer_id):
                member=membership(obj.requested_by,obj.manufacturer.slug);require_capability(member,'commercial',writing=True)
                source=Document.objects.filter(pk=obj.document_id,version=obj.source_version,status__in=['approved','issued'],valid_until__gte=timezone.localdate()).first()
                if not source or not allowed(obj.manufacturer):outcome='skipped'
            if outcome!='skipped':
                text,html=render(obj);brand=' '.join(obj.manufacturer.name.split());message=EmailMultiAlternatives(obj.subject,text,formataddr((brand,settings.DEFAULT_FROM_EMAIL)),[obj.recipient],reply_to=[obj.snapshot['company']['email']] if obj.snapshot['company']['email'] else None,headers={'Message-ID':f'<quotation-{obj.pk}@manufacturing.local>'});message.attach_alternative(html,'text/html');message.attach('quotation-'+str(obj.pk)+'.html',html,'text/html')
                if message.send(fail_silently=False)==1:outcome='local_saved' if delivery_mode=='local_test' else 'sent'
        except Exception:outcome='uncertain' # Never expose credentials/addresses in transport errors; never retry blindly.
        with worker_scope():
            obj=QuotationEmail.objects.select_for_update().get(pk=pk,lease=lease,status='processing');obj.status=outcome;obj.lease=None;obj.lease_until=None;obj.sent_at=timezone.now() if outcome in ['sent','local_saved'] else None;obj.version+=1;obj.save();audit(obj,outcome)
        if outcome=='sent':
            try:
                with tenant_scope(obj.requested_by_id,obj.manufacturer_id):
                    document=Document.objects.select_for_update().get(pk=obj.document_id)
                    if document.status=='approved' and document.version==obj.source_version:services.transition(document,obj.requested_by,'issue',f'Quotation email delivery {obj.pk} accepted by mail transport.')
            except Exception:pass # Delivery remains a fact even when source has moved; do not resend.
        processed+=1
    return {'mode':delivery_mode,'processed':processed}
