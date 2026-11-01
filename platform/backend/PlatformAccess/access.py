from django.conf import settings
from django.db import connection
from django.utils import timezone
from .models import Entitlement,Invoice


def local_pilot_allowed():
    return settings.DEBUG and getattr(settings,'ALLOW_LOCAL_PILOT_ACCESS',True)


def status(manufacturer):
    # This also serves the SQLite-only isolated UI preview. PostgreSQL uses the
    # same effective conditions in its security-definer RLS helper.
    policy=Entitlement.objects.filter(manufacturer=manufacturer).first()
    if not manufacturer.active:return 'inactive'
    if not policy or policy.mode=='setup_required':return 'setup_required'
    if policy.mode=='suspended':return 'suspended'
    now=timezone.now()
    if policy.mode=='local_pilot' and not local_pilot_allowed():return 'setup_required'
    if policy.mode=='active':
        if not policy.valid_from or not policy.valid_until:return 'setup_required'
        if policy.valid_from>now:return 'scheduled'
        if policy.valid_until<=now:return 'expired'
    from django.db.models import F
    if Invoice.objects.filter(manufacturer=manufacturer,status='issued',due_at__lte=now,amount__gt=F('paid_amount')).exists():return 'overdue'
    return 'local_pilot' if policy.mode=='local_pilot' else 'active'


def allowed(manufacturer):
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT public.zentro_license_allows(%s,%s)',[manufacturer.pk,local_pilot_allowed()])
            return cursor.fetchone()[0]
    return status(manufacturer) in ['active','local_pilot']


def user_allowed(user,slug=None):
    if user.is_superuser and not slug:return True
    memberships=user.membership_set.filter(active=True,manufacturer__active=True).select_related('manufacturer')
    if slug:memberships=memberships.filter(manufacturer__slug=slug)
    return any(allowed(member.manufacturer) for member in memberships)
