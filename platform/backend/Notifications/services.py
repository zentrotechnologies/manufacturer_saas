from django.core.validators import validate_email
from django.core.exceptions import ValidationError as EmailError
from django.db import transaction
from django.utils import timezone
from PlatformAccess.services import Conflict
from rest_framework.exceptions import ValidationError
from core.models import Membership
from .models import Notice,Delivery,Preference,PreferenceEvent,Attempt
from .context import worker_scope
from core.audit_remarks import audit_remark, require_manual_reason


def notify_request(event):
    """Write durable facts inside the business transaction; never call a broker."""
    if event.action not in ['submit','approve','reject','withdraw']:return
    request=event.request
    recipients=set(request.approvers.filter(revision=event.revision).values_list('manager_id',flat=True))
    if event.action!='submit':recipients.add(request.employee_id)
    recipients.discard(Membership.objects.filter(manufacturer=event.manufacturer,user=event.actor).values_list('pk',flat=True).first())
    verb={'submit':'awaits your review','approve':'was approved','reject':'was rejected','withdraw':'was withdrawn'}[event.action]
    with worker_scope():
        for member in Membership.objects.filter(manufacturer=event.manufacturer,pk__in=recipients,active=True,user__is_active=True).select_related('user'):
            notice,created=Notice.objects.get_or_create(request_event=event,recipient=member,
                defaults={'manufacturer':event.manufacturer,'title':f'Request REQ-{request.pk:06d} {verb} · revision {event.revision}'})
            if not created or not Preference.objects.filter(recipient=member,email_enabled=True).exists():continue
            address=member.user.email.strip()
            try:validate_email(address)
            except EmailError:continue
            Delivery.objects.create(manufacturer=event.manufacturer,notice=notice,address=address,available_at=timezone.now())


@transaction.atomic
def preferences(member,data):
    Membership.objects.select_for_update().get(pk=member.pk)
    obj,_=Preference.objects.get_or_create(recipient=member,defaults={'manufacturer':member.manufacturer})
    if obj.version!=data['version']:raise Conflict('Notification settings changed. Refresh before saving.')
    if data['email_enabled']:
        try:validate_email(member.user.email.strip())
        except EmailError:raise ValidationError('Ask your administrator to configure a valid assigned email first.')
    obj.email_enabled=data['email_enabled'];obj.version+=1;obj.save()
    PreferenceEvent.objects.create(manufacturer=member.manufacturer,recipient=member,actor=member.user,
        reason=audit_remark(data['reason']),email_enabled=obj.email_enabled,version=obj.version)
    return obj


@transaction.atomic
def retry(member,delivery_id,data):
    obj=Delivery.objects.select_for_update(of=('self',)).get(pk=delivery_id,manufacturer=member.manufacturer)
    if obj.version!=data['version']:raise Conflict('Delivery changed. Refresh before retrying.')
    if obj.status not in ['failed','uncertain','skipped']:raise Conflict('Only failed, skipped or uncertain deliveries can be retried.')
    if obj.status=='uncertain' and not data['accept_duplicate_risk']:
        raise Conflict('The previous send outcome is unknown. Acknowledge that retrying may send a duplicate.')
    obj.status='pending';obj.cycle_attempts=0;obj.available_at=timezone.now();obj.last_code='manual_retry';obj.version+=1;obj.save()
    Attempt.objects.create(manufacturer=obj.manufacturer,delivery=obj,actor=member.user,action='manual_retry',code='duplicate_possible' if data['accept_duplicate_risk'] else '',reason=data['reason'])
    return obj
