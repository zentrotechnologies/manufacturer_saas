import uuid
from django.conf import settings
from django.db import models


class Pack(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    order=models.ForeignKey('Commercial.Document',on_delete=models.PROTECT,related_name='packing_records')
    shipment=models.ForeignKey('Shipment',null=True,blank=True,on_delete=models.PROTECT,related_name='packages')
    reference=models.CharField(max_length=80)
    status=models.CharField(max_length=20,default='draft')
    version=models.PositiveIntegerField(default=0)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    order_snapshot=models.JSONField(default=dict)
    package_type=models.CharField(max_length=20,default='crate')
    net_weight=models.DecimalField(max_digits=12,decimal_places=3)
    gross_weight=models.DecimalField(max_digits=12,decimal_places=3)
    length_cm=models.DecimalField(max_digits=10,decimal_places=2)
    width_cm=models.DecimalField(max_digits=10,decimal_places=2)
    height_cm=models.DecimalField(max_digits=10,decimal_places=2)
    marks=models.CharField(max_length=500)
    seal_number=models.CharField(max_length=100,blank=True)
    handling_instructions=models.TextField(blank=True)
    notes=models.TextField(blank=True)
    packed_at=models.DateTimeField(null=True,blank=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','reference'],name='fulfilment_pack_reference'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_pack_request'),
            models.CheckConstraint(check=models.Q(status__in=['draft','submitted','packed','dispatched','rejected','cancelled'],package_type__in=['crate','carton','pallet','bundle','loose']),name='fulfilment_pack_state'),
            models.CheckConstraint(check=models.Q(net_weight__gt=0,gross_weight__gte=models.F('net_weight'),length_cm__gt=0,width_cm__gt=0,height_cm__gt=0),name='fulfilment_pack_measurements')]
        indexes=[models.Index(fields=['manufacturer','status','order'])]


class PackLine(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    pack=models.ForeignKey(Pack,on_delete=models.PROTECT,related_name='lines')
    order_line=models.ForeignKey('Commercial.Line',on_delete=models.PROTECT,related_name='packed_lines')
    output=models.ForeignKey('ManufacturingProduction.OutputReport',null=True,blank=True,on_delete=models.PROTECT,related_name='packed_lines')
    balance=models.ForeignKey('ManufacturingSupply.Balance',on_delete=models.PROTECT,related_name='packing_lines')
    item_snapshot=models.JSONField(default=dict)
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    held_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    order_reopened_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    output_reusable_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    class Meta:
        ordering=['id']
        constraints=[models.CheckConstraint(check=models.Q(quantity__gt=0,held_quantity__gte=0,held_quantity__lte=models.F('quantity')),name='fulfilment_pack_line_values'),
            models.CheckConstraint(check=models.Q(order_reopened_quantity__gte=0,order_reopened_quantity__lte=models.F('quantity'),output_reusable_quantity__gte=0,output_reusable_quantity__lte=models.F('order_reopened_quantity')),name='fulfilment_pack_reopened_values')]


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    pack=models.ForeignKey(Pack,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    reason=models.TextField(blank=True)
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)


class Attachment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    pack=models.ForeignKey(Pack,on_delete=models.PROTECT,related_name='attachments')
    file=models.FileField(upload_to='fulfilment_attachments/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)


class NumberSequence(models.Model):
    manufacturer=models.OneToOneField('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    last_number=models.PositiveIntegerField(default=0)


class Shipment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    order=models.ForeignKey('Commercial.Document',on_delete=models.PROTECT,related_name='shipments')
    order_snapshot=models.JSONField(default=dict)
    reference=models.CharField(max_length=80)
    status=models.CharField(max_length=20,default='draft')
    version=models.PositiveIntegerField(default=0)
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    planned_dispatch=models.DateField()
    expected_delivery=models.DateField()
    transport_mode=models.CharField(max_length=20)
    carrier_name=models.CharField(max_length=200)
    vehicle_number=models.CharField(max_length=100,blank=True)
    driver_name=models.CharField(max_length=150,blank=True)
    driver_phone=models.CharField(max_length=25,blank=True)
    tracking_reference=models.CharField(max_length=150,blank=True)
    document_reference=models.CharField(max_length=200,blank=True)
    delivery_contact=models.CharField(max_length=150)
    delivery_phone=models.CharField(max_length=25)
    destination_address=models.TextField()
    instructions=models.TextField(blank=True)
    notes=models.TextField(blank=True)
    dispatched_at=models.DateTimeField(null=True,blank=True)
    delivered_at=models.DateTimeField(null=True,blank=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','reference'],name='fulfilment_shipment_reference'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_shipment_request'),
            models.CheckConstraint(check=models.Q(status__in=['draft','submitted','approved','dispatched','in_transit','exception','delivered','closed','rejected','cancelled'],transport_mode__in=['road','rail','sea','air','courier','customer_pickup']),name='fulfilment_shipment_state'),
            models.CheckConstraint(check=models.Q(expected_delivery__gte=models.F('planned_dispatch')),name='fulfilment_shipment_dates')]
        indexes=[models.Index(fields=['manufacturer','status','expected_delivery'])]


class ShipmentEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    reason=models.TextField(blank=True)
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)


class ShipmentAttachment(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='attachments')
    kind=models.CharField(max_length=30,choices=[(s,s.replace('_',' ').title()) for s in ['transport_document','delivery_evidence','damage_evidence','return_inspection','carrier_claim']])
    file=models.FileField(upload_to='shipment_attachments/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)


class TransitEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='transit_events')
    kind=models.CharField(max_length=20,choices=[(s,s.replace('_',' ').title()) for s in ['in_transit','out_for_delivery','delayed','failed_attempt']])
    occurred_at=models.DateTimeField()
    location=models.CharField(max_length=200)
    reference=models.CharField(max_length=200,blank=True)
    notes=models.TextField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_transit_request')]


class DeliveryReceipt(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='deliveries')
    occurred_at=models.DateTimeField()
    recipient_name=models.CharField(max_length=150)
    recipient_phone=models.CharField(max_length=25,blank=True)
    receipt_reference=models.CharField(max_length=200)
    notes=models.TextField()
    proof=models.ForeignKey(ShipmentAttachment,on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_delivery_request')]


class DeliveryLine(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    receipt=models.ForeignKey(DeliveryReceipt,on_delete=models.PROTECT,related_name='lines')
    pack_line=models.ForeignKey(PackLine,on_delete=models.PROTECT,related_name='deliveries')
    accepted_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    damaged_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    refused_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    notes=models.CharField(max_length=2000,blank=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['receipt','pack_line'],name='fulfilment_delivery_line_unique'),
            models.CheckConstraint(check=models.Q(accepted_quantity__gte=0,damaged_quantity__gte=0,refused_quantity__gte=0)&(models.Q(accepted_quantity__gt=0)|models.Q(damaged_quantity__gt=0)|models.Q(refused_quantity__gt=0)),name='fulfilment_delivery_quantities')]


class ReturnReceipt(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='return_receipts')
    delivery_line=models.ForeignKey(DeliveryLine,on_delete=models.PROTECT,related_name='returns')
    received_at=models.DateTimeField()
    accepted_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    scrap_quantity=models.DecimalField(max_digits=14,decimal_places=3,default=0)
    location=models.ForeignKey('ManufacturingSupply.Location',null=True,blank=True,on_delete=models.PROTECT,related_name='+')
    inspection_notes=models.TextField()
    proof=models.ForeignKey(ShipmentAttachment,on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_return_request'),
            models.CheckConstraint(check=models.Q(accepted_quantity__gte=0,scrap_quantity__gte=0)&(models.Q(accepted_quantity__gt=0)|models.Q(scrap_quantity__gt=0)),name='fulfilment_return_quantities')]


class TransitLoss(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    shipment=models.ForeignKey(Shipment,on_delete=models.PROTECT,related_name='losses')
    pack_line=models.ForeignKey(PackLine,on_delete=models.PROTECT,related_name='losses')
    quantity=models.DecimalField(max_digits=14,decimal_places=3)
    reason=models.TextField()
    claim_reference=models.CharField(max_length=200)
    proof=models.ForeignKey(ShipmentAttachment,on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    client_request_id=models.UUIDField(default=uuid.uuid4)
    request_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='fulfilment_loss_request'),
            models.CheckConstraint(check=models.Q(quantity__gt=0),name='fulfilment_loss_quantity')]


class ServiceAcceptance(models.Model):
    """Append-only customer acceptance or evidenced exact reversal; no stock movement."""
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    order_line = models.ForeignKey('Commercial.Line', on_delete=models.PROTECT, related_name='service_acceptances')
    reversal_of = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversal')
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    occurred_at = models.DateTimeField()
    customer_name = models.CharField(max_length=200)
    reference = models.CharField(max_length=150)
    notes = models.TextField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_request_id = models.UUIDField(default=uuid.uuid4)
    request_hash = models.CharField(max_length=64)
    file = models.FileField(upload_to='service_acceptances/')
    original_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='service_acceptance_positive'),
            models.UniqueConstraint(fields=['manufacturer', 'client_request_id'], name='service_acceptance_request_once'),
            models.UniqueConstraint(fields=['id', 'manufacturer'], name='service_acceptance_tenant_key'),
        ]
