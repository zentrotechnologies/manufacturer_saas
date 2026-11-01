from django.conf import settings
from django.db import models
import uuid
from .permission_models import RolePermissionPolicy, RolePermissionEvent, ManufacturerEntitlement, ManufacturerRole, PermissionChange


class AccountSession(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    identifier = models.UUIDField(default=uuid.uuid4, unique=True)
    revoked = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class Manufacturer(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    industry = models.CharField(max_length=100)
    website = models.URLField(blank=True)
    active = models.BooleanField(default=True)
    legal_name = models.CharField(max_length=200, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=25, blank=True)
    address = models.TextField(blank=True)
    gstin = models.CharField(max_length=15, blank=True)
    primary_color = models.CharField(max_length=7, default='#087f74')
    brand_tagline = models.CharField(max_length=120, blank=True)
    logo = models.ImageField(upload_to='manufacturer_logos/', blank=True)

    def __str__(self):
        return self.name


class Membership(models.Model):
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=20, choices=[('admin', 'Manufacturer Admin'), ('employee', 'Employee')])
    active = models.BooleanField(default=True)
    assigned_role = models.ForeignKey('core.ManufacturerRole', null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'user'], name='unique_membership')]
        constraints += [models.UniqueConstraint(fields=['id','manufacturer'],name='membership_tenant_key')]


class Workflow(models.Model):
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    stages = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'name', 'version'], name='unique_workflow_version')]


class WorkOrder(models.Model):
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    reference = models.CharField(max_length=80)
    customer = models.CharField(max_length=200)
    product = models.CharField(max_length=200)
    # Snapshot the route so later workflow edits cannot change an active order.
    stages = models.JSONField(default=list)
    stage_index = models.PositiveIntegerField(default=0)
    revision = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'reference'], name='unique_tenant_order_reference')]


class OrderEvent(models.Model):
    order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    previous_stage = models.CharField(max_length=100, blank=True)
    stage = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
