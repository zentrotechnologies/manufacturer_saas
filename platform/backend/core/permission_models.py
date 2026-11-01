from django.conf import settings
from django.db import models


class RolePermissionPolicy(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    role = models.CharField(max_length=20, choices=[('admin', 'Manufacturer Admin'), ('employee', 'Employee')])
    rules = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'role'], name='unique_manufacturer_role_policy'),
            models.UniqueConstraint(fields=['id', 'manufacturer'], name='role_policy_tenant_key'),
            models.CheckConstraint(condition=models.Q(role__in=['admin', 'employee']), name='role_policy_known_role')]


class RolePermissionEvent(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    policy = models.ForeignKey(RolePermissionPolicy, on_delete=models.PROTECT, related_name='history')
    version = models.PositiveIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actor_label = models.CharField(max_length=150)
    reason = models.CharField(max_length=2000)
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['policy', 'version'], name='role_policy_exact_revision')]


class ManufacturerEntitlement(models.Model):
    manufacturer = models.OneToOneField('core.Manufacturer', on_delete=models.PROTECT)
    rules = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)


class ManufacturerRole(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    name = models.CharField(max_length=80)
    rules = models.JSONField(default=dict)
    active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['manufacturer', 'name'], name='manufacturer_role_name'),
            models.UniqueConstraint(fields=['id', 'manufacturer'], name='custom_role_tenant_key')]


class PermissionChange(models.Model):
    manufacturer = models.ForeignKey('core.Manufacturer', on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actor_label = models.CharField(max_length=150)
    kind = models.CharField(max_length=20)
    target = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=2000)
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
