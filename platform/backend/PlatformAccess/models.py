import uuid
from django.conf import settings
from django.db import models


class Entitlement(models.Model):
    manufacturer=models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='entitlement')
    mode=models.CharField(max_length=20,default='setup_required',choices=[(s,s.replace('_',' ').title()) for s in ['setup_required','active','suspended','local_pilot']])
    valid_from=models.DateTimeField(null=True,blank=True)
    valid_until=models.DateTimeField(null=True,blank=True)
    plan_name=models.CharField(max_length=150,blank=True)
    notes=models.TextField(blank=True)
    version=models.PositiveIntegerField(default=0)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.CheckConstraint(check=models.Q(mode__in=['setup_required','active','suspended','local_pilot']),name='access_entitlement_mode'),
            models.CheckConstraint(check=~models.Q(mode='active')|models.Q(valid_from__isnull=False,valid_until__isnull=False,valid_until__gt=models.F('valid_from')),name='access_active_period')]


class Invoice(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    reference=models.CharField(max_length=80)
    description=models.CharField(max_length=500)
    due_at=models.DateTimeField()
    amount=models.DecimalField(max_digits=14,decimal_places=2)
    paid_amount=models.DecimalField(max_digits=14,decimal_places=2,default=0)
    currency=models.CharField(max_length=3,default='INR')
    status=models.CharField(max_length=10,default='draft')
    notes=models.TextField(blank=True)
    version=models.PositiveIntegerField(default=0)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','reference'],name='access_invoice_reference'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='access_invoice_request'),
            models.CheckConstraint(check=models.Q(amount__gt=0,paid_amount__gte=0,paid_amount__lte=models.F('amount'),status__in=['draft','issued','void'],currency__in=['INR','USD','EUR','GBP']),name='access_invoice_values')]
        indexes=[models.Index(fields=['manufacturer','status','due_at'])]


class Payment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    invoice=models.ForeignKey(Invoice,on_delete=models.PROTECT,related_name='payments')
    kind=models.CharField(max_length=10,choices=[('payment','Payment'),('reversal','Correction reversal')])
    original=models.OneToOneField('self',null=True,blank=True,on_delete=models.PROTECT,related_name='reversal')
    amount=models.DecimalField(max_digits=14,decimal_places=2)
    occurred_at=models.DateTimeField()
    external_reference=models.CharField(max_length=200)
    reason=models.TextField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='access_payment_request'),
            models.CheckConstraint(check=models.Q(amount__gt=0)&(models.Q(kind='payment',original__isnull=True)|models.Q(kind='reversal',original__isnull=False)),name='access_payment_values')]


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    invoice=models.ForeignKey(Invoice,null=True,blank=True,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    reason=models.TextField()
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)


class NumberSequence(models.Model):
    manufacturer=models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    last_number=models.PositiveIntegerField(default=0)
