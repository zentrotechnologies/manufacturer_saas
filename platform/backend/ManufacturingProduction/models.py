import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Job(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    reference=models.CharField(max_length=80)
    package=models.ForeignKey('ManufacturingEngineering.Package',on_delete=models.PROTECT,related_name='production_jobs')
    source_snapshot=models.JSONField(default=dict)
    output_item=models.ForeignKey('ManufacturingMasters.Item',on_delete=models.PROTECT,related_name='+')
    order_line=models.ForeignKey('Commercial.Line',null=True,blank=True,on_delete=models.PROTECT,related_name='production_jobs')
    parent_material=models.ForeignKey('Material',null=True,blank=True,on_delete=models.PROTECT,related_name='child_jobs')
    title=models.CharField(max_length=200)
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    planned_start=models.DateField(default=timezone.localdate)
    due_date=models.DateField()
    output_location=models.ForeignKey('ManufacturingSupply.Location',on_delete=models.PROTECT,related_name='+')
    instructions=models.TextField(blank=True)
    status=models.CharField(max_length=20,default='draft')
    version=models.PositiveIntegerField(default=0)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64,blank=True)
    completion_notes=models.TextField(blank=True)
    unproduced_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','reference'],name='production_reference_unique'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='production_request_unique'),
            models.CheckConstraint(check=models.Q(quantity__gt=0,status__in=['draft','submitted','approved','released','in_progress','completed','closed','rejected','cancelled']),name='production_job_values'),
            models.CheckConstraint(check=models.Q(unproduced_quantity__gte=0,unproduced_quantity__lte=models.F('quantity')),name='production_unproduced_values')]
        indexes=[models.Index(fields=['manufacturer','status','due_date'])]


class Material(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='materials')
    source_line=models.ForeignKey('ManufacturingEngineering.BOMLine',on_delete=models.PROTECT,related_name='+')
    item=models.ForeignKey('ManufacturingMasters.Item',on_delete=models.PROTECT,related_name='+')
    item_snapshot=models.JSONField(default=dict)
    position=models.PositiveIntegerField()
    operation_position=models.PositiveIntegerField(default=1)
    net_quantity=models.DecimalField(max_digits=14,decimal_places=3)
    planned_quantity=models.DecimalField(max_digits=14,decimal_places=3)
    supply_route=models.CharField(max_length=10)
    child_bom=models.ForeignKey('ManufacturingEngineering.Package',null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    class Meta:
        ordering=['position','id']
        constraints=[models.CheckConstraint(check=models.Q(net_quantity__gt=0,planned_quantity__gte=models.F('net_quantity'),operation_position__gte=1),name='production_material_values')]


class Operation(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='operations')
    position=models.PositiveIntegerField()
    name=models.CharField(max_length=100)
    instructions=models.TextField(blank=True)
    assignee=models.ForeignKey('core.Membership',null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    class Meta:
        ordering=['position','id']
        constraints=[models.UniqueConstraint(fields=['job','position'],name='production_operation_position')]


class Reservation(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    material=models.ForeignKey(Material,on_delete=models.PROTECT,related_name='reservations')
    balance=models.ForeignKey('ManufacturingSupply.Balance',on_delete=models.PROTECT,related_name='production_reservations')
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    remaining=models.DecimalField(max_digits=14,decimal_places=3)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(check=models.Q(quantity__gt=0,remaining__gte=0,remaining__lte=models.F('quantity')),name='production_reservation_values')]


class MaterialEntry(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='material_entries')
    material=models.ForeignKey(Material,on_delete=models.PROTECT,related_name='entries')
    kind=models.CharField(max_length=10,choices=[(k,k.title()) for k in ['reserve','release','issue','return','consume','scrap']])
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    reservation=models.ForeignKey(Reservation,null=True,blank=True,on_delete=models.PROTECT,related_name='entries')
    source_issue=models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='dispositions')
    location=models.ForeignKey('ManufacturingSupply.Location',null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    lot=models.CharField(max_length=100,blank=True)
    variance_authorized=models.BooleanField(default=False)
    reason=models.CharField(max_length=2000)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-id']
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='production_material_request'),
            models.CheckConstraint(check=models.Q(quantity__gt=0,kind__in=['reserve','release','issue','return','consume','scrap']),name='production_material_entry_values'),
            models.CheckConstraint(check=models.Q(kind__in=['reserve','release','issue'],reservation__isnull=False,source_issue__isnull=True)|models.Q(kind__in=['return','consume','scrap'],reservation__isnull=True,source_issue__isnull=False),name='production_material_entry_source')]


class OperationEntry(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='operation_entries')
    operation=models.ForeignKey(Operation,on_delete=models.PROTECT,related_name='entries')
    kind=models.CharField(max_length=10,choices=[('production','Production'),('rework','Rework')])
    source_output=models.ForeignKey('OutputReport',null=True,blank=True,on_delete=models.PROTECT,related_name='rework_logs')
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    good_quantity=models.DecimalField(max_digits=14,decimal_places=3)
    minutes=models.DecimalField(max_digits=10,decimal_places=2)
    operator_name=models.CharField(max_length=200)
    notes=models.CharField(max_length=2000,blank=True)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-id']
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='production_operation_request'),
            models.CheckConstraint(check=models.Q(quantity__gt=0,good_quantity__gte=0,good_quantity__lte=models.F('quantity'),minutes__gte=0,kind__in=['production','rework']),name='production_operation_entry_values'),
            models.CheckConstraint(check=models.Q(kind='production',source_output__isnull=True)|models.Q(kind='rework',source_output__isnull=False,good_quantity=models.F('quantity')),name='production_operation_entry_source')]


class OutputReport(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='outputs')
    parent=models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='rework_outputs')
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    accepted_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    scrap_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    rework_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    lot=models.CharField(max_length=100,blank=True)
    location=models.ForeignKey('ManufacturingSupply.Location',on_delete=models.PROTECT,related_name='+')
    status=models.CharField(max_length=10,default='pending')
    inspection_notes=models.TextField(blank=True)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    inspected_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    inspected_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        ordering=['-id']
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='production_output_request'),
            models.CheckConstraint(check=models.Q(quantity__gt=0,accepted_quantity__gte=0,scrap_quantity__gte=0,rework_quantity__gte=0,status__in=['pending','inspected','posted','cancelled']),name='production_output_values'),
            models.CheckConstraint(check=models.Q(status__in=['pending','cancelled'])|models.Q(quantity=models.F('accepted_quantity')+models.F('scrap_quantity')+models.F('rework_quantity')),name='production_output_disposition')]


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    reason=models.TextField(blank=True)
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:ordering=['-id']


class Attachment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    job=models.ForeignKey(Job,on_delete=models.PROTECT,related_name='attachments')
    file=models.FileField(upload_to='production_documents/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)


class NumberSequence(models.Model):
    manufacturer=models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='production_sequence')
    last_number=models.PositiveIntegerField(default=0)
