from django.db import connection
from django.db.models.signals import post_save
from django.dispatch import receiver
from core.models import Manufacturer
from .models import Entitlement


@receiver(post_save,sender=Manufacturer)
def provision_access(sender,instance,created,raw=False,**kwargs):
    # PostgreSQL provisions this row with its database trigger, including raw SQL.
    if created and not raw and connection.vendor!='postgresql':
        Entitlement.objects.get_or_create(manufacturer=instance)
