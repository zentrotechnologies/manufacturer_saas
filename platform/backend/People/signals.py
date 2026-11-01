from django.db import connection
from django.db.models.signals import post_save
from django.dispatch import receiver
from core.models import Membership
from .models import Profile


@receiver(post_save,sender=Membership)
def provision(sender,instance,created,raw=False,**kwargs):
    if created and not raw and connection.vendor!='postgresql':
        Profile.objects.get_or_create(membership=instance,defaults={'manufacturer_id':instance.manufacturer_id})
