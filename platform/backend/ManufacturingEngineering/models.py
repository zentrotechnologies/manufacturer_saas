import uuid
from django.conf import settings
from django.db import models


class Package(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    family = models.UUIDField(default=uuid.uuid4)
    revision = models.PositiveIntegerField(default=1)
    revision_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='revisions')
    reference = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=[('order','Order engineering'),('standard','Standard BOM')])
    order_line = models.ForeignKey('Commercial.Line', null=True, blank=True, on_delete=models.PROTECT, related_name='engineering_packages')
    template = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='order_copies')
    output_item = models.ForeignKey('ManufacturingMasters.Item', on_delete=models.PROTECT, related_name='engineering_packages')
    output_snapshot = models.JSONField(default=dict)
    variant = models.CharField(max_length=100, blank=True)
    title = models.CharField(max_length=200)
    specifications = models.TextField(blank=True)
    output_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    design_required = models.BooleanField(default=True)
    customer_approval_required = models.BooleanField(default=True)
    design_waiver = models.TextField(blank=True)
    customer_approval_reference = models.CharField(max_length=500, blank=True)
    release_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, default='draft')
    version = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['manufacturer','reference'],name='engineering_reference_unique'),
            models.UniqueConstraint(fields=['manufacturer','family','revision'],name='engineering_revision_unique'),
            models.UniqueConstraint(fields=['manufacturer','order_line'],condition=models.Q(status='released',kind='order'),name='engineering_order_release_unique'),
            models.UniqueConstraint(fields=['manufacturer','output_item','variant'],condition=models.Q(status='released',kind='standard'),name='engineering_standard_release_unique'),
            models.CheckConstraint(check=models.Q(output_quantity__gt=0,revision__gte=1),name='engineering_positive_output'),
            models.CheckConstraint(check=models.Q(status__in=['draft','submitted','approved','customer_approved','released','rejected','superseded','cancelled']),name='engineering_valid_status'),
            models.CheckConstraint(check=(models.Q(kind='order',order_line__isnull=False)|models.Q(kind='standard',order_line__isnull=True)),name='engineering_order_link'),
        ]
        indexes=[models.Index(fields=['manufacturer','kind','status'])]


class BOMLine(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT)
    package = models.ForeignKey(Package,on_delete=models.PROTECT,related_name='lines')
    position = models.PositiveIntegerField()
    item = models.ForeignKey('ManufacturingMasters.Item',on_delete=models.PROTECT)
    item_snapshot = models.JSONField(default=dict)
    quantity = models.DecimalField(max_digits=12,decimal_places=3)
    scrap_percent = models.DecimalField(max_digits=5,decimal_places=2,default=0)
    supply_route = models.CharField(max_length=10,choices=[('buy','Buy'),('make','Make')])
    child_bom = models.ForeignKey(Package,null=True,blank=True,on_delete=models.PROTECT,related_name='used_by_lines')
    operation = models.CharField(max_length=100,blank=True)
    notes = models.CharField(max_length=1000,blank=True)

    class Meta:
        ordering=['position','id']
        constraints=[models.CheckConstraint(check=models.Q(quantity__gt=0,scrap_percent__gte=0,scrap_percent__lte=100,supply_route__in=['buy','make']),name='engineering_valid_component')]


class Drawing(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT)
    package = models.ForeignKey(Package,on_delete=models.PROTECT,related_name='drawings')
    kind = models.CharField(max_length=10,choices=[('drawing','Drawing'),('evidence','Approval evidence')])
    drawing_number = models.CharField(max_length=100)
    drawing_revision = models.CharField(max_length=30)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to='engineering_documents/')
    original_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    withdrawn = models.BooleanField(default=False)
    withdrawal_reason = models.CharField(max_length=1000,blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['package','kind','drawing_number','drawing_revision'],name='engineering_drawing_identity')]


class Event(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='engineering_events')
    package = models.ForeignKey(Package,on_delete=models.PROTECT,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='engineering_events')
    action = models.CharField(max_length=30)
    previous_status = models.CharField(max_length=20,blank=True)
    status = models.CharField(max_length=20)
    reason = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering=['-id']


class NumberSequence(models.Model):
    manufacturer = models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='engineering_sequence')
    last_number = models.PositiveIntegerField(default=0)
