import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.db.models.functions import Lower


class Location(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    code=models.CharField(max_length=40)
    name=models.CharField(max_length=200)
    address=models.TextField(blank=True)
    active=models.BooleanField(default=True)
    version=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(Lower('code'),'manufacturer',name='supply_location_code_unique')]


class Document(models.Model):
    KINDS=[('request','Purchase request'),('purchase','Purchase order'),('receipt','Goods receipt / inspection'),
           ('return','Vendor return'),('adjustment','Stock adjustment'),('transfer','Location transfer')]
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    kind=models.CharField(max_length=12,choices=KINDS)
    reference=models.CharField(max_length=80)
    status=models.CharField(max_length=20,default='draft')
    version=models.PositiveIntegerField(default=0)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64,blank=True)
    source=models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='children')
    package=models.ForeignKey('ManufacturingEngineering.Package',null=True,blank=True,on_delete=models.PROTECT,related_name='supply_documents')
    source_snapshot=models.JSONField(default=dict)
    vendor=models.ForeignKey('ManufacturingMasters.Party',null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    vendor_snapshot=models.JSONField(default=dict)
    document_date=models.DateField(default=timezone.localdate)
    expected_date=models.DateField(null=True,blank=True)
    external_reference=models.CharField(max_length=150,blank=True)
    invoice_reference=models.CharField(max_length=150,blank=True)
    payment_terms=models.TextField(blank=True)
    delivery_terms=models.TextField(blank=True)
    currency=models.CharField(max_length=3,default='INR')
    from_location=models.ForeignKey(Location,null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    to_location=models.ForeignKey(Location,null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    adjustment_direction=models.CharField(max_length=10,choices=[('increase','Increase'),('decrease','Decrease')],default='increase')
    notes=models.TextField(blank=True)
    close_reason=models.TextField(blank=True)
    subtotal=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    tax_amount=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    total_amount=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['manufacturer','reference'],name='supply_reference_unique'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='supply_request_id_unique'),
            models.CheckConstraint(check=models.Q(kind__in=['request','purchase','receipt','return','adjustment','transfer'],status__in=['draft','submitted','approved','issued','closed','posted','rejected','cancelled']),name='supply_document_choices'),
            models.CheckConstraint(check=models.Q(subtotal__gte=0,tax_amount__gte=0,total_amount=models.F('subtotal')+models.F('tax_amount')),name='supply_document_totals'),
        ]
        indexes=[models.Index(fields=['manufacturer','kind','status'])]


class Line(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    document=models.ForeignKey(Document,on_delete=models.PROTECT,related_name='lines')
    position=models.PositiveIntegerField()
    item=models.ForeignKey('ManufacturingMasters.Item',on_delete=models.PROTECT,related_name='+')
    item_snapshot=models.JSONField(default=dict)
    source_line=models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='children')
    required_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    accepted_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    lot=models.CharField(max_length=100,blank=True)
    return_bucket=models.CharField(max_length=10,choices=[('accepted','Accepted stock'),('rejected','Rejected vendor-owned goods')],default='accepted')
    unit_price=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    tax_percent=models.DecimalField(max_digits=5,decimal_places=2,default=0)
    base_amount=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    tax_amount=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    notes=models.CharField(max_length=1000,blank=True)
    class Meta:
        ordering=['position','id']
        constraints=[models.CheckConstraint(check=models.Q(quantity__gt=0,required_quantity__gte=0,accepted_quantity__gte=0,accepted_quantity__lte=models.F('quantity'),unit_price__gte=0,tax_percent__gte=0,tax_percent__lte=100),name='supply_line_values')]


class Balance(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    item=models.ForeignKey('ManufacturingMasters.Item',on_delete=models.PROTECT,related_name='+')
    location=models.ForeignKey(Location,on_delete=models.PROTECT,related_name='+')
    lot=models.CharField(max_length=100,blank=True)
    tracking=models.CharField(max_length=10,default='none')
    quantity=models.DecimalField(max_digits=16,decimal_places=3,default=0)
    reserved=models.DecimalField(max_digits=16,decimal_places=3,default=0)
    version=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['manufacturer','item','location','lot'],name='supply_balance_key'),
            models.UniqueConstraint(fields=['manufacturer','item','lot'],condition=models.Q(tracking='serial',quantity__gt=0),name='supply_serial_one_location'),
            models.CheckConstraint(check=models.Q(reserved__gte=0,quantity__gte=models.F('reserved'),tracking__in=['none','lot','serial']),name='supply_balance_nonnegative'),
            models.CheckConstraint(check=~models.Q(tracking='serial')|models.Q(quantity__in=[0,1],reserved__in=[0,1]),name='supply_serial_quantity'),
        ]


class Movement(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    balance=models.ForeignKey(Balance,on_delete=models.PROTECT,related_name='movements')
    item_snapshot=models.JSONField(default=dict)
    quantity=models.DecimalField(max_digits=16,decimal_places=3)
    balance_after=models.DecimalField(max_digits=16,decimal_places=3)
    source_kind=models.CharField(max_length=30)
    source_key=models.CharField(max_length=150)
    reference_label=models.CharField(max_length=100,blank=True)
    document=models.ForeignKey(Document,null=True,blank=True,on_delete=models.PROTECT,related_name='movements')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.CharField(max_length=1000)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','source_key'],name='supply_movement_once'),
            models.CheckConstraint(check=~models.Q(quantity=0)&models.Q(balance_after__gte=0),name='supply_movement_values')]
        ordering=['-id']


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    document=models.ForeignKey(Document,null=True,blank=True,on_delete=models.PROTECT,related_name='events')
    location=models.ForeignKey(Location,null=True,blank=True,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=30)
    reason=models.TextField(blank=True)
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-id']
        constraints=[models.CheckConstraint(check=models.Q(document__isnull=False,location__isnull=True)|models.Q(document__isnull=True,location__isnull=False),name='supply_event_parent')]


class Attachment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    document=models.ForeignKey(Document,on_delete=models.PROTECT,related_name='attachments')
    file=models.FileField(upload_to='supply_documents/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)


class NumberSequence(models.Model):
    manufacturer=models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='supply_sequence')
    last_number=models.PositiveIntegerField(default=0)
