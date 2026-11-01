from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class MasterRecord(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Item(MasterRecord):
    TYPES = [('raw', 'Raw material'), ('purchased', 'Purchased component'),
             ('made', 'Made component'), ('subassembly', 'Subassembly'),
             ('finished', 'Finished product'), ('service', 'Service')]
    UNITS = [(u, u) for u in ['NOS', 'SET', 'KG', 'G', 'TON', 'M', 'MM', 'M2', 'M3', 'L', 'HOUR']]
    item_type = models.CharField(max_length=20, choices=TYPES)
    unit = models.CharField(max_length=10, choices=UNITS)
    supply_route = models.CharField(max_length=10, choices=[('buy', 'Buy'), ('make', 'Make'), ('mixed', 'Make or buy')])
    description = models.TextField(blank=True)
    specifications = models.TextField(blank=True)
    hsn_code = models.CharField(max_length=8, blank=True)
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    reorder_level = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    lead_time_days = models.PositiveIntegerField(default=0)
    tracking = models.CharField(max_length=10, choices=[('none', 'No tracking'), ('lot', 'Lot / batch'), ('serial', 'Serial number')], default='none')

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower('code'), 'manufacturer', name='masters_item_code_unique'),
            models.CheckConstraint(check=models.Q(tax_percent__gte=0, tax_percent__lte=100, reorder_level__gte=0), name='masters_item_values'),
            models.CheckConstraint(check=models.Q(item_type__in=['raw','purchased','made','subassembly','finished','service'], unit__in=['NOS','SET','KG','G','TON','M','MM','M2','M3','L','HOUR'], supply_route__in=['buy','make','mixed'], tracking__in=['none','lot','serial']), name='masters_item_choices'),
        ]
        indexes = [models.Index(fields=['manufacturer', 'active', 'name'])]


class Party(MasterRecord):
    kind = models.CharField(max_length=10, choices=[('customer','Customer'),('vendor','Vendor'),('both','Customer and vendor')])
    legal_name = models.CharField(max_length=200, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=25, blank=True)
    gstin = models.CharField(max_length=15, blank=True)
    billing_address = models.TextField(blank=True)
    shipping_address = models.TextField(blank=True)
    payment_terms = models.TextField(blank=True)
    credit_days = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower('code'), 'manufacturer', name='masters_party_code_unique'),
            models.CheckConstraint(check=models.Q(kind__in=['customer','vendor','both']), name='masters_party_kind'),
        ]
        indexes = [models.Index(fields=['manufacturer', 'kind', 'active'])]


class AuditEvent(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    record_type = models.CharField(max_length=10)
    record_id = models.PositiveBigIntegerField()
    action = models.CharField(max_length=20)
    reason = models.CharField(max_length=1000, blank=True)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['manufacturer','record_type','record_id'])]
