from django.conf import settings
from django.db import models

class HRRecord(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    version=models.PositiveIntegerField(default=0)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: abstract=True

class Joining(HRRecord):
    employee=models.OneToOneField('core.Membership',on_delete=models.PROTECT,related_name='joining_case')
    joining_date=models.DateField()
    checklist=models.JSONField(default=list)
    status=models.CharField(max_length=20,default='draft')
    notes=models.TextField(blank=True)
    completed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='+')
    completed_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer'],name='hr_joining_tenant'),models.CheckConstraint(condition=models.Q(status__in=['draft','completed']),name='hr_joining_status')]

class JoiningFile(HRRecord):
    joining=models.ForeignKey(Joining,on_delete=models.PROTECT,related_name='documents')
    category=models.CharField(max_length=100)
    file=models.FileField(upload_to='employee_documents/')
    original_name=models.CharField(max_length=200)
    content_type=models.CharField(max_length=50)
    size=models.PositiveIntegerField()
    checksum=models.CharField(max_length=64)
    status=models.CharField(max_length=20,default='pending')
    review_note=models.TextField(blank=True)
    reviewed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='+')
    reviewed_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(status__in=['pending','verified','rejected','withdrawn']),name='hr_file_status')]

class AttendanceCorrection(HRRecord):
    arrival_punch=models.ForeignKey('Attendance.Punch',on_delete=models.PROTECT,null=True,blank=True,related_name='correction_requests')
    employee=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    work_date=models.DateField()
    arrival=models.DateTimeField()
    departure=models.DateTimeField()
    reason=models.TextField()
    status=models.CharField(max_length=20,default='submitted')
    decided_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='+')
    decision_note=models.TextField(blank=True)
    decided_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(departure__gt=models.F('arrival')),name='hr_correction_interval'),models.CheckConstraint(condition=models.Q(status__in=['submitted','approved','rejected','withdrawn']),name='hr_correction_status'),models.UniqueConstraint(fields=['employee','work_date'],condition=models.Q(status__in=['submitted','approved']),name='hr_correction_live_day')]

class PayrollPolicy(HRRecord):
    name=models.CharField(max_length=150)
    effective_from=models.DateField()
    divisor=models.PositiveIntegerField()
    shift_minutes=models.PositiveIntegerField()
    weekly_off=models.CharField(max_length=100)
    overtime_hourly_rate=models.DecimalField(max_digits=12,decimal_places=2)
    leave_rule=models.TextField()
    late_rule=models.TextField()
    statutory_rule=models.TextField()
    approval_note=models.TextField()
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(divisor__gte=1,divisor__lte=31,shift_minutes__gte=1,shift_minutes__lte=1440,overtime_hourly_rate__gte=0),name='hr_policy_values')]

class PayrollRun(HRRecord):
    period=models.DateField()
    policy=models.ForeignKey(PayrollPolicy,on_delete=models.PROTECT,related_name='+')
    policy_snapshot=models.JSONField()
    status=models.CharField(max_length=20,default='draft')
    notes=models.TextField()
    reviewed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='+')
    reviewed_at=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manufacturer','period'],name='hr_run_month_once'),models.UniqueConstraint(fields=['id','manufacturer'],name='hr_run_tenant'),models.CheckConstraint(condition=models.Q(status__in=['draft','submitted','approved','rejected']),name='hr_run_status')]

class PayrollEntry(HRRecord):
    included=models.BooleanField(default=True)
    run=models.ForeignKey(PayrollRun,on_delete=models.PROTECT,related_name='entries')
    employee=models.ForeignKey('core.Membership',on_delete=models.PROTECT,related_name='+')
    identity=models.JSONField()
    monthly_salary=models.DecimalField(max_digits=14,decimal_places=2)
    paid_days=models.DecimalField(max_digits=5,decimal_places=2)
    overtime_hours=models.DecimalField(max_digits=7,decimal_places=2)
    additions=models.JSONField(default=list)
    deductions=models.JSONField(default=list)
    attendance_note=models.TextField()
    attendance_snapshot=models.JSONField(default=dict)
    gross=models.DecimalField(max_digits=14,decimal_places=2)
    deduction_total=models.DecimalField(max_digits=14,decimal_places=2)
    net=models.DecimalField(max_digits=14,decimal_places=2)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['run','employee'],name='hr_entry_employee_once'),models.CheckConstraint(condition=models.Q(monthly_salary__gte=0,paid_days__gte=0,overtime_hours__gte=0,gross__gte=0,deduction_total__gte=0,net__gte=0)&models.Q(net=models.F('gross')-models.F('deduction_total')),name='hr_entry_values')]

class HREvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    kind=models.CharField(max_length=30)
    record_id=models.PositiveBigIntegerField()
    action=models.CharField(max_length=30)
    reason=models.TextField()
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
