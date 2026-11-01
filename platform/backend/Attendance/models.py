from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class Workplace(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    name=models.CharField(max_length=120)
    address=models.TextField()
    latitude=models.DecimalField(max_digits=9,decimal_places=6)
    longitude=models.DecimalField(max_digits=10,decimal_places=6)
    radius_metres=models.DecimalField(max_digits=8,decimal_places=2)
    maximum_accuracy_metres=models.DecimalField(max_digits=7,decimal_places=2)
    active=models.BooleanField(default=True)
    version=models.PositiveIntegerField(default=0)

    class Meta:
        constraints=[models.UniqueConstraint(Lower('name'),'manufacturer',name='attendance_workplace_name'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='attendance_workplace_tenant'),
            models.CheckConstraint(condition=models.Q(latitude__gte=-90,latitude__lte=90,longitude__gte=-180,longitude__lte=180),name='attendance_workplace_coordinates'),
            models.CheckConstraint(condition=models.Q(radius_metres__gte=1,radius_metres__lte=50000,maximum_accuracy_metres__gte=1,maximum_accuracy_metres__lte=5000)&models.Q(maximum_accuracy_metres__lte=models.F('radius_metres')),name='attendance_workplace_geometry')]


class WorkplaceEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    workplace=models.ForeignKey(Workplace,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    version=models.PositiveIntegerField()
    reason=models.TextField()
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['workplace','version'],name='attendance_workplace_event_once')]


class Punch(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    employee=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    workplace=models.ForeignKey(Workplace,on_delete=models.PROTECT,related_name='+')
    kind=models.CharField(max_length=3)
    session=models.UUIDField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    workplace_snapshot=models.JSONField()
    latitude=models.DecimalField(max_digits=9,decimal_places=6)
    longitude=models.DecimalField(max_digits=10,decimal_places=6)
    accuracy_metres=models.DecimalField(max_digits=7,decimal_places=2)
    distance_metres=models.DecimalField(max_digits=10,decimal_places=3)
    captured_at=models.DateTimeField()
    received_at=models.DateTimeField(default=timezone.now)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['employee','client_request_id'],name='attendance_punch_request_once'),
            models.UniqueConstraint(fields=['session','kind'],name='attendance_punch_session_once'),
            models.CheckConstraint(condition=models.Q(kind__in=['in','out']),name='attendance_punch_kind'),
            models.CheckConstraint(condition=models.Q(latitude__gte=-90,latitude__lte=90,longitude__gte=-180,longitude__lte=180,accuracy_metres__gte=0,accuracy_metres__lte=5000,distance_metres__gte=0),name='attendance_punch_geometry')]
