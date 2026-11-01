from django.conf import settings
from django.db import models


class Preference(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    recipient=models.OneToOneField('core.Membership',on_delete=models.PROTECT,related_name='+')
    email_enabled=models.BooleanField(default=False)
    version=models.PositiveIntegerField(default=0)


class PreferenceEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    recipient=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    email_enabled=models.BooleanField()
    version=models.PositiveIntegerField()
    created_at=models.DateTimeField(auto_now_add=True)


class Notice(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    recipient=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    request_event=models.ForeignKey('EmployeeRequests.Event',on_delete=models.PROTECT,related_name='+')
    title=models.CharField(max_length=240)
    read_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['request_event','recipient'],name='notifications_event_recipient'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='notifications_notice_tenant')]
        indexes=[models.Index(fields=['recipient','-id'],name='notifications_inbox')]


class Delivery(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    notice=models.OneToOneField(Notice,on_delete=models.PROTECT,related_name='delivery')
    address=models.EmailField(max_length=254)
    status=models.CharField(max_length=20,default='pending')
    attempts=models.PositiveIntegerField(default=0)
    cycle_attempts=models.PositiveIntegerField(default=0)
    available_at=models.DateTimeField()
    lease=models.UUIDField(null=True)
    lease_until=models.DateTimeField(null=True)
    last_code=models.CharField(max_length=40,blank=True)
    version=models.PositiveIntegerField(default=0)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.CheckConstraint(check=models.Q(status__in=['pending','processing','sent','local_saved','failed','skipped','uncertain']),name='notifications_delivery_status'),
            models.CheckConstraint(check=(models.Q(status='processing',lease__isnull=False,lease_until__isnull=False)|(~models.Q(status='processing')&models.Q(lease__isnull=True,lease_until__isnull=True))),name='notifications_delivery_lease')]
        indexes=[models.Index(fields=['status','available_at'],name='notifications_due')]


class Attempt(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    delivery=models.ForeignKey(Delivery,on_delete=models.PROTECT,related_name='history')
    action=models.CharField(max_length=30)
    code=models.CharField(max_length=40,blank=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='+')
    reason=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
