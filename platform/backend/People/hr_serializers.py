from rest_framework import serializers
from PlatformAccess.serializers import StrictInput

class ChecklistInput(StrictInput):
    name=serializers.CharField(max_length=120)
    required=serializers.BooleanField()
    completed=serializers.BooleanField()
    evidence_category=serializers.CharField(max_length=100,allow_blank=True)
    note=serializers.CharField(max_length=1000,allow_blank=True)
class JoiningInput(StrictInput):
    employee=serializers.IntegerField(min_value=1)
    joining_date=serializers.DateField()
    checklist=ChecklistInput(many=True,min_length=1,max_length=50)
    notes=serializers.CharField(max_length=4000,allow_blank=True)
    reason=serializers.CharField(max_length=1000,required=False,allow_blank=True,default='')
    version=serializers.IntegerField(min_value=0,required=False)
class CorrectionInput(StrictInput):
    work_date=serializers.DateField()
    arrival=serializers.DateTimeField()
    departure=serializers.DateTimeField()
    reason=serializers.CharField(min_length=10,max_length=2000)
class PolicyInput(StrictInput):
    name=serializers.CharField(max_length=150)
    effective_from=serializers.DateField()
    divisor=serializers.IntegerField(min_value=1,max_value=31)
    shift_minutes=serializers.IntegerField(min_value=1,max_value=1440)
    weekly_off=serializers.CharField(max_length=100)
    overtime_hourly_rate=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
    leave_rule=serializers.CharField(min_length=10,max_length=4000)
    late_rule=serializers.CharField(min_length=10,max_length=4000)
    statutory_rule=serializers.CharField(min_length=10,max_length=4000)
    approval_note=serializers.CharField(min_length=10,max_length=4000)
class RunInput(StrictInput):
    period=serializers.DateField()
    policy=serializers.IntegerField(min_value=1)
    notes=serializers.CharField(min_length=10,max_length=4000)
class AmountInput(StrictInput):
    name=serializers.CharField(max_length=100)
    amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
class EntryInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    employee=serializers.IntegerField(min_value=1)
    monthly_salary=serializers.DecimalField(max_digits=14,decimal_places=2,min_value=0)
    paid_days=serializers.DecimalField(max_digits=5,decimal_places=2,min_value=0)
    overtime_hours=serializers.DecimalField(max_digits=7,decimal_places=2,min_value=0)
    additions=AmountInput(many=True,max_length=30)
    deductions=AmountInput(many=True,max_length=30)
    attendance_note=serializers.CharField(min_length=10,max_length=4000)
    reason=serializers.CharField(max_length=1000,required=False,allow_blank=True,default='')
class ActionInput(StrictInput):
    action=serializers.ChoiceField(choices=['complete','approve','reject','withdraw','submit','reopen','verify','withdraw_file'])
    version=serializers.IntegerField(min_value=0)
    reason=serializers.CharField(min_length=10,max_length=2000)
