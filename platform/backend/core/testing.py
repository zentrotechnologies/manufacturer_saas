"""Explicit licensed manufacturers for workflow tests; no production bypass."""
from datetime import timedelta
from django.utils import timezone
from core.models import Manufacturer


def licensed_manufacturer(**values):
    from PlatformAccess.models import Entitlement
    tenant=Manufacturer.objects.create(**values)
    Entitlement.objects.update_or_create(manufacturer=tenant,defaults={'mode':'active','valid_from':timezone.now()-timedelta(days=1),
        'valid_until':timezone.now()+timedelta(days=30),'plan_name':'Isolated automated test fixture'})
    return tenant


def license_fixture(tenant):
    from PlatformAccess.models import Entitlement
    Entitlement.objects.update_or_create(manufacturer=tenant,defaults={'mode':'active','valid_from':timezone.now()-timedelta(days=1),
        'valid_until':timezone.now()+timedelta(days=30),'plan_name':'Isolated automated test fixture'})
    return tenant
