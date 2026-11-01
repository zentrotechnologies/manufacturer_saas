from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Profile(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    membership=models.OneToOneField('core.Membership',on_delete=models.PROTECT,related_name='employee_profile')
    employee_code=models.CharField(max_length=40,blank=True,default='')
    department=models.CharField(max_length=120,blank=True)
    designation=models.CharField(max_length=120,blank=True)
    work_location=models.CharField(max_length=200,blank=True)
    employment_type=models.CharField(max_length=20,blank=True,choices=[('','Not configured'),('permanent','Permanent'),('contract','Contract'),('apprentice','Apprentice'),('temporary','Temporary')])
    joined_on=models.DateField(null=True,blank=True)
    notes=models.TextField(blank=True)
    version=models.PositiveIntegerField(default=0)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(Lower('employee_code'),'manufacturer',condition=~models.Q(employee_code=''),name='people_unique_employee_code'),
            models.UniqueConstraint(fields=['id','manufacturer'],name='people_profile_tenant_key'),
            models.CheckConstraint(check=models.Q(employment_type__in=['','permanent','contract','apprentice','temporary']),name='people_employment_type')]


class ReportingLine(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    employee=models.ForeignKey(Profile,on_delete=models.PROTECT,related_name='reporting_lines')
    manager=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    active=models.BooleanField(default=True)
    assigned_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    ended_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['employee','manager'],condition=models.Q(active=True),name='people_active_reporting_line')]


class Event(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    employee=models.ForeignKey(Profile,on_delete=models.PROTECT,related_name='events')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    reason=models.TextField()
    snapshot=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True)

from .hr_models import Joining, JoiningFile, AttendanceCorrection, PayrollPolicy, PayrollRun, PayrollEntry, HREvent
