import re
import uuid
import time
from datetime import timedelta
from email.mime.image import MIMEImage
from email.utils import formataddr
from smtplib import SMTPException
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone
from django.utils.html import escape
from core.tenancy import tenant_scope
from PlatformAccess.access import allowed
from EmployeeRequests.models import Request,Event
from People.models import ReportingLine
from .models import Delivery,Preference,Attempt
from .context import worker_scope

LOCAL=['django.core.mail.backends.filebased.EmailBackend','django.core.mail.backends.locmem.EmailBackend']

def delivery_mode():
    if not settings.NOTIFICATION_EMAIL_ENABLED:return 'disabled'
    if settings.DEBUG and settings.EMAIL_BACKEND in LOCAL:return 'local_test'
    if (settings.EMAIL_BACKEND=='django.core.mail.backends.smtp.EmailBackend' and settings.EMAIL_HOST
        and settings.DEFAULT_FROM_EMAIL and '@localhost' not in settings.DEFAULT_FROM_EMAIL
        and settings.EMAIL_USE_TLS!=settings.EMAIL_USE_SSL):return 'smtp'
    return 'unconfigured'

def history(obj,action,code=''):
    Attempt.objects.create(manufacturer_id=obj.manufacturer_id,delivery=obj,action=action,code=code)

def expire_leases():
    with worker_scope():
        now=timezone.now()
        # An expired lease may have sent already. Never blindly redeliver it.
        qs=Delivery.objects.select_for_update(skip_locked=True).filter(status='processing',lease_until__lte=now).order_by('id')[:50]
        for obj in qs:
            obj.status='uncertain';obj.lease=None;obj.lease_until=None;obj.last_code='lease_expired';obj.version+=1;obj.save();history(obj,'uncertain','lease_expired')

def claim():
    expire_leases()
    with worker_scope():
        now=timezone.now()
        obj=Delivery.objects.select_for_update(skip_locked=True).filter(status='pending',available_at__lte=now).order_by('available_at','id').first()
        if obj is None:return None
        obj.status='processing';obj.lease=uuid.uuid4();obj.lease_until=now+timedelta(minutes=3)
        obj.attempts+=1;obj.cycle_attempts+=1;obj.version+=1;obj.save();history(obj,'claimed')
        return obj.pk,obj.lease

def prepared(delivery_id,lease):
    with worker_scope():
        obj=Delivery.objects.select_related('notice__recipient__user','manufacturer').get(pk=delivery_id,status='processing',lease=lease)
        member=obj.notice.recipient
        with tenant_scope(member.user_id,member.manufacturer_id):
            if not member.active or not member.user.is_active or not allowed(obj.manufacturer):return obj,'access_unavailable'
            if not Preference.objects.filter(recipient=member,email_enabled=True).exists():return obj,'opted_out'
            if member.user.email.strip().lower()!=obj.address.strip().lower():return obj,'email_changed'
            event=Event.objects.filter(pk=obj.notice.request_event_id).first()
            if event is None:return obj,'source_unavailable'
            request=Request.objects.filter(pk=event.request_id,manufacturer_id=member.manufacturer_id).first()
            if not request:return obj,'source_unavailable'
            if not (request.employee_id==member.pk or member.role=='admin' or
                (request.status!='draft' and request.approvers.filter(revision=request.revision,manager=member).exists())):return obj,'source_unavailable'
            if request.revision!=event.revision:return obj,'superseded_revision'
            if event.action=='submit' and request.status!='submitted':return obj,'source_resolved'
            if event.action=='submit' and not ReportingLine.objects.filter(employee__membership_id=request.employee_id,manager=member,active=True).exists():return obj,'manager_unassigned'
            return obj,''

def send(obj):
    factory=obj.manufacturer;brand=' '.join(factory.name.split())
    colour=factory.primary_color if re.fullmatch(r'#[0-9a-fA-F]{6}',factory.primary_color or '') else '#087f74'
    text=f'{brand}\n\n{obj.notice.title}\n\nSign in to your manufacturer workspace and open Notifications to review the current request. This message does not contain the private request details.'
    image=None
    if factory.logo:
        try:
            with factory.logo.open('rb') as uploaded:data=uploaded.read(2*1024*1024+1)
            if len(data)<=2*1024*1024:
                image=MIMEImage(data);image.add_header('Content-ID','<manufacturer-brand-logo>');image.add_header('Content-Disposition','inline',filename='company-logo.png')
        except (OSError,TypeError,ValueError):image=None
    logo='<img src="cid:manufacturer-brand-logo" alt="Company logo" style="max-width:180px;max-height:80px">' if image else ''
    html=f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;border-top:5px solid {colour};padding:24px">{logo}<h1>{escape(brand)}</h1><p>{escape(obj.notice.title)}</p><p>Sign in to your manufacturer workspace and open Notifications to review the current request.</p></div>'
    message=EmailMultiAlternatives(f'{brand} — request update',text,formataddr((brand,settings.DEFAULT_FROM_EMAIL)),[obj.address],
        headers={'Message-ID':f'<manufacturing-notification-{obj.pk}@notifications.local>'})
    message.attach_alternative(html,'text/html')
    if image:message.mixed_subtype='related';message.attach(image)
    return message.send(fail_silently=False)==1

def finish(delivery_id,lease,status,code=''):
    with worker_scope():
        obj=Delivery.objects.select_for_update().filter(pk=delivery_id,status='processing',lease=lease).first()
        if obj is None:return False
        obj.status=status;obj.last_code=code;obj.lease=None;obj.lease_until=None;obj.version+=1
        if status=='pending':obj.available_at=timezone.now()+timedelta(seconds=min(3600,30*2**min(obj.cycle_attempts,7)))
        obj.save();history(obj,status,code);return True

def drain(limit=50):
    mode=delivery_mode()
    if mode not in ['smtp','local_test']:
        expire_leases()
        return {'mode':mode,'processed':0}
    count=0;started=time.monotonic()
    for _ in range(max(1,min(int(limit),100))):
        if time.monotonic()-started>=90:break
        claimed=claim()
        if claimed is None:break
        pk,lease=claimed
        try:
            obj,skip=prepared(pk,lease)
            if skip:finish(pk,lease,'skipped',skip)
            elif send(obj):finish(pk,lease,'local_saved' if mode=='local_test' else 'sent')
            else:finish(pk,lease,'pending' if obj.cycle_attempts<8 else 'failed','backend_no_acceptance')
        except (OSError,SMTPException):
            # The transport may have accepted before the connection failed.
            finish(pk,lease,'uncertain','transport_outcome_unknown')
        except Exception:
            # Do not store raw exceptions: they can contain addresses or credentials.
            finish(pk,lease,'uncertain','processing_interrupted')
        count+=1
    return {'mode':mode,'processed':count}
