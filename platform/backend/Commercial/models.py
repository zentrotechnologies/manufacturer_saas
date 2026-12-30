from django.conf import settings
from django.db import models
from django.utils import timezone


class Document(models.Model):
    KINDS = [('enquiry', 'Enquiry'), ('quotation', 'Quotation'), ('sales_order', 'Sales order')]
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    kind = models.CharField(max_length=20, choices=KINDS)
    reference = models.CharField(max_length=80)
    status = models.CharField(max_length=20, default='draft')
    version = models.PositiveIntegerField(default=0)
    revision_number = models.PositiveIntegerField(default=1)
    source = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='conversions')
    revision_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='revisions')
    tracking_order = models.OneToOneField('core.WorkOrder', null=True, blank=True, on_delete=models.PROTECT, related_name='commercial_document')
    document_date = models.DateField(default=timezone.localdate)
    customer_name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=150, blank=True)
    customer_email = models.EmailField(blank=True)
    customer_phone = models.CharField(max_length=25, blank=True)
    customer_gstin = models.CharField(max_length=15, blank=True)
    billing_address = models.TextField(blank=True)
    shipping_address = models.TextField(blank=True)
    subject = models.CharField(max_length=250)
    quotation_details = models.JSONField(default=dict, blank=True)
    enquiry_details = models.JSONField(default=dict, blank=True)
    enquiry_channel = models.CharField(max_length=20, default='direct')
    currency = models.CharField(max_length=3, default='INR')
    requested_delivery = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    customer_po = models.CharField(max_length=100, blank=True)
    customer_po_date = models.DateField(null=True, blank=True)
    payment_terms = models.TextField(blank=True)
    delivery_terms = models.TextField(blank=True)
    warranty_terms = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    freight_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    subtotal = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'reference'], name='commercial_reference_per_tenant'),
            models.CheckConstraint(check=models.Q(kind__in=['enquiry','quotation','sales_order']),name='commercial_valid_kind'),
            models.CheckConstraint(check=models.Q(status__in=['draft','submitted','qualified','approved','issued','accepted','rejected','confirmed','cancelled','superseded']),name='commercial_valid_status'),
            models.CheckConstraint(check=models.Q(subtotal__gte=0,discount_amount__gte=0,tax_amount__gte=0,freight_amount__gte=0,total_amount__gte=0),name='commercial_nonnegative_totals'),
            models.CheckConstraint(check=models.Q(total_amount=models.F('subtotal')-models.F('discount_amount')+models.F('tax_amount')+models.F('freight_amount')),name='commercial_total_reconciles')]
        indexes = [models.Index(fields=['manufacturer', 'kind', 'status'])]


class Line(models.Model):
    item = models.ForeignKey("ManufacturingMasters.Item", null=True, blank=True, on_delete=models.PROTECT)
    fulfilment_route = models.CharField(max_length=12, default="manufactured", choices=[("manufactured", "Manufactured"), ("purchased", "Purchased / resale"), ("service", "Service")])
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name='items')
    position = models.PositiveIntegerField()
    description = models.CharField(max_length=1000)
    specifications = models.TextField(blank=True)
    hsn_code = models.CharField(max_length=20, blank=True)
    unit = models.CharField(max_length=20, default='NOS')
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    # Empty for legacy fixed charges and other manufacturers.
    aircare_details = models.JSONField(default=dict, blank=True)
    supply = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    installation = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    base_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    class Meta:
        ordering = ['position', 'id']
        constraints=[models.CheckConstraint(check=models.Q(quantity__gt=0,unit_price__gte=0,discount_percent__gte=0,discount_percent__lte=100,tax_percent__gte=0,tax_percent__lte=100),name='commercial_valid_line_values')]


class Event(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=30)
    previous_status = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=20)
    reason = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class NumberSequence(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    kind = models.CharField(max_length=20)
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'kind', 'year'], name='commercial_number_sequence')]


class Attachment(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name='attachments')
    file = models.FileField(upload_to='commercial_attachments/')
    original_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class QuotationEmail(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT)
    document=models.ForeignKey(Document,on_delete=models.PROTECT,related_name='email_deliveries')
    requested_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_request_id=models.UUIDField()
    source_version=models.PositiveIntegerField()
    recipient=models.EmailField()
    subject=models.CharField(max_length=250)
    snapshot=models.JSONField()
    reason=models.TextField()
    status=models.CharField(max_length=20,default='pending')
    lease=models.UUIDField(null=True)
    lease_until=models.DateTimeField(null=True)
    version=models.PositiveIntegerField(default=0)
    created_at=models.DateTimeField(auto_now_add=True)
    sent_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','requested_by','client_request_id'],name='commercial_mail_request_once'),models.UniqueConstraint(fields=['id','manufacturer'],name='commercial_mail_tenant'),models.CheckConstraint(condition=models.Q(status__in=['pending','processing','sent','local_saved','uncertain','skipped']),name='commercial_mail_status')]

class QuotationEmailEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT)
    delivery=models.ForeignKey(QuotationEmail,on_delete=models.PROTECT,related_name='events')
    action=models.CharField(max_length=30)
    created_at=models.DateTimeField(auto_now_add=True)
