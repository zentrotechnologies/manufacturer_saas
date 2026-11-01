from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class RequestType(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    name=models.CharField(max_length=120)
    instructions=models.TextField()
    dates_required=models.BooleanField(default=False)
    active=models.BooleanField(default=True)
    version=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(Lower('name'),'manufacturer',name='requests_type_name'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='requests_type_tenant')]


class Request(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    employee=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    request_type=models.ForeignKey(RequestType,on_delete=models.PROTECT,related_name='+')
    subject=models.CharField(max_length=200)
    details=models.TextField()
    start_date=models.DateField(null=True,blank=True)
    end_date=models.DateField(null=True,blank=True)
    status=models.CharField(max_length=20,default='draft')
    revision=models.PositiveIntegerField(default=1)
    version=models.PositiveIntegerField(default=0)
    type_snapshot=models.JSONField(default=dict)
    submitted_at=models.DateTimeField(null=True)
    decided_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer'],name='requests_request_tenant'),
            models.CheckConstraint(check=models.Q(status__in=['draft','submitted','approved','rejected','withdrawn']),name='requests_status'),
            models.CheckConstraint(check=models.Q(revision__gte=1),name='requests_revision'),
            models.CheckConstraint(check=(models.Q(start_date__isnull=True,end_date__isnull=True)|models.Q(start_date__isnull=False,end_date__isnull=False,end_date__gte=models.F('start_date'))),name='requests_dates')]


class Approver(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    request=models.ForeignKey(Request,on_delete=models.PROTECT,related_name='approvers')
    revision=models.PositiveIntegerField()
    manager=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    identity=models.JSONField(default=dict)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['request','revision','manager'],name='requests_approver_once')]


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    request=models.ForeignKey(Request,on_delete=models.PROTECT,related_name='events')
    revision=models.PositiveIntegerField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=30)
    reason=models.TextField()
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer'],name='requests_event_tenant')]


class TypeEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    request_type=models.ForeignKey(RequestType,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)
