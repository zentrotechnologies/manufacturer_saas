"""Reviewed HR records and manual-attestation payroll; never initiate salary payments."""
import calendar,json
from decimal import Decimal,ROUND_HALF_UP
from datetime import timedelta
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction,connection
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from core.models import Membership,Manufacturer
from core.permissions import require_capability
from PlatformAccess.services import Conflict
from .models import Joining,JoiningFile,AttendanceCorrection,PayrollPolicy,PayrollRun,PayrollEntry,HREvent,ReportingLine
from core.audit_remarks import audit_remark, require_manual_reason

MODELS={'joining':Joining,'corrections':AttendanceCorrection,'policies':PayrollPolicy,'payroll':PayrollRun,'entries':PayrollEntry,'documents':JoiningFile}
def packed(value):return json.loads(json.dumps(value,cls=DjangoJSONEncoder))
def admin(member):
    require_capability(member,'people',writing=True)
    if member.role!='admin':raise PermissionDenied('Manufacturer Admin required for HR administration.')
def lock(member):Manufacturer.objects.select_for_update().get(pk=member.manufacturer_id)
def employee(member,pk):return get_object_or_404(Membership.objects.select_related('user'),manufacturer=member.manufacturer,pk=pk,active=True,user__is_active=True)
def version(obj,data):
    if obj.version!=data.get('version'):raise Conflict('This record changed. Refresh before continuing.')
def audit(member,kind,obj,action,reason):
    data=model_to_dict(obj,exclude=['file']);data['id']=obj.pk
    if kind=='payroll':data['entries']=list(obj.entries.values())
    HREvent.objects.create(manufacturer=member.manufacturer,actor=member.user,kind=kind,record_id=obj.pk,action=action,reason=audit_remark(reason),snapshot=packed(data))
def scope(member,kind):
    qs=MODELS[kind].objects.filter(manufacturer=member.manufacturer)
    if member.role=='admin':return qs
    if kind=='joining':return qs.filter(employee=member)
    if kind=='documents':return qs.filter(joining__employee=member)
    if kind=='corrections':return qs.filter(Q(employee=member)|Q(employee_id__in=ReportingLine.objects.filter(manager=member,active=True).values('employee__membership_id')))
    if kind=='entries':return qs.filter(employee=member,included=True).extra(where=['public.zentro_hr_payslip("People_payrollentry".manufacturer_id,"People_payrollentry".run_id,"People_payrollentry".employee_id)']) if connection.vendor=='postgresql' else qs.filter(employee=member,included=True,run__status='approved')
    return qs.none()
def record(obj):
    data=packed(model_to_dict(obj,exclude=['file']));data['id']=obj.pk
    if hasattr(obj,'employee_id'):
        data['employee_name']=obj.employee.user.get_full_name() or obj.employee.user.username
    if isinstance(obj,PayrollRun):
        entries=list(obj.entries.filter(included=True));data['entry_count']=len(entries);data['gross_total']=str(sum((x.gross for x in entries),Decimal(0)));data['net_total']=str(sum((x.net for x in entries),Decimal(0)))
    if isinstance(obj,JoiningFile):data['url']=f'/api/People/{obj.manufacturer.slug}/workforce/documents/{obj.pk}/download/'
    return data

@transaction.atomic
def save_joining(member,data,pk=None):
    admin(member);lock(member);person=employee(member,data['employee'])
    obj=get_object_or_404(Joining.objects.select_for_update(),manufacturer=member.manufacturer,pk=pk) if pk else Joining(manufacturer=member.manufacturer,employee=person,created_by=member.user)
    if pk:
        version(obj,data)
        if obj.status!='draft' or obj.employee_id!=person.pk:raise ValidationError('Only the same employee draft may be edited.')
    if not person.employee_profile.employee_code or not person.employee_profile.designation:raise ValidationError('Set employee code and designation in the work profile first.')
    names=[x['name'].casefold() for x in data['checklist']]
    if len(names)!=len(set(names)):raise ValidationError({'checklist':'Checklist names must be unique.'})
    obj.joining_date=data['joining_date'];obj.checklist=packed(data['checklist']);obj.notes=data['notes'];obj.version+=1;obj.save();audit(member,'joining',obj,'updated' if pk else 'created',data['reason']);return obj

@transaction.atomic
def correction(member,data):
    lock(member)
    if data['work_date']>timezone.localdate() or data['departure']>timezone.now():raise ValidationError('Future attendance cannot be requested.')
    if timezone.localtime(data['arrival']).date()!=data['work_date']:raise ValidationError({'arrival':'Arrival must fall on the selected work date.'})
    duration=data['departure']-data['arrival']
    if not timedelta(0)<duration<=timedelta(hours=24):raise ValidationError({'departure':'Choose a positive interval no longer than 24 hours.'})
    if not ReportingLine.objects.filter(employee__membership=member,manager__active=True,manager__user__is_active=True,active=True).exclude(manager=member).exists():raise ValidationError('Assign an active reporting manager before requesting a correction.')
    from Attendance.models import Punch
    source=Punch.objects.filter(manufacturer=member.manufacturer,employee=member,kind='in',received_at__date=data['work_date']).order_by('-id').first()
    obj=AttendanceCorrection.objects.create(manufacturer=member.manufacturer,employee=member,created_by=member.user,arrival_punch=source,**data);audit(member,'corrections',obj,'submitted',data['reason']);return obj

@transaction.atomic
def policy(member,data):
    admin(member);lock(member)
    obj=PayrollPolicy.objects.create(manufacturer=member.manufacturer,created_by=member.user,**data);audit(member,'policies',obj,'created',data['approval_note']);return obj

@transaction.atomic
def run(member,data):
    admin(member);lock(member)
    rule=get_object_or_404(PayrollPolicy,manufacturer=member.manufacturer,pk=data['policy'])
    if data['period'].day!=1 or rule.effective_from>data['period']:raise ValidationError('Use the first day of the payroll month and an effective policy.')
    obj=PayrollRun.objects.create(manufacturer=member.manufacturer,created_by=member.user,period=data['period'],policy=rule,policy_snapshot=packed(model_to_dict(rule)),notes=data['notes']);audit(member,'payroll',obj,'created',data['notes']);return obj

def cents(value):return value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
@transaction.atomic
def entry(member,pk,data):
    admin(member);lock(member);obj=get_object_or_404(PayrollRun.objects.select_for_update(),manufacturer=member.manufacturer,pk=pk);version(obj,data)
    if obj.status!='draft':raise ValidationError('Only a draft payroll can be edited.')
    person=employee(member,data['employee']);profile=person.employee_profile
    if not Joining.objects.filter(employee=person,status='completed').exists():raise ValidationError('Complete the employee joining checklist before adding payroll.')
    days=Decimal(obj.policy_snapshot['divisor'])
    if data['paid_days']>days:raise ValidationError({'paid_days':'Paid days exceed the saved policy divisor.'})
    end=obj.period.replace(day=calendar.monthrange(obj.period.year,obj.period.month)[1])
    if profile.joined_on and profile.joined_on>end:raise ValidationError('Employee joined after this payroll month.')
    if AttendanceCorrection.objects.filter(employee=person,work_date__range=(obj.period,end),status='submitted').exists():raise ValidationError('Resolve pending attendance corrections for this employee before payroll.')
    from Attendance.models import Punch
    attendance={'period_start':str(obj.period),'period_end':str(end),'original_punches':list(Punch.objects.filter(employee=person,received_at__date__range=(obj.period,end)).values('id','session','kind','received_at')),'approved_corrections':list(AttendanceCorrection.objects.filter(employee=person,work_date__range=(obj.period,end),status='approved').values('id','work_date','arrival','departure','decided_by_id','decided_at')),'basis':'Manual paid-day attestation; original GPS punches are retained. No automatic late/leave/statutory inference.'}
    for group in ('additions','deductions'):
        names=[x['name'].casefold() for x in data[group]]
        if len(names)!=len(set(names)):raise ValidationError({group:'Component names must be unique.'})
    gross=cents(data['monthly_salary']*data['paid_days']/days)+cents(data['overtime_hours']*Decimal(obj.policy_snapshot['overtime_hourly_rate']))+sum((x['amount'] for x in data['additions']),Decimal(0))
    deduction=sum((x['amount'] for x in data['deductions']),Decimal(0));net=gross-deduction
    if net<0 or gross>=Decimal('1000000000000'):raise ValidationError('Deductions exceed gross or amounts exceed the supported limit.')
    values={k:data[k] for k in ('monthly_salary','paid_days','overtime_hours','attendance_note')};values.update(included=True,additions=packed(data['additions']),deductions=packed(data['deductions']),identity={'name':person.user.get_full_name() or person.user.username,'employee_code':profile.employee_code,'designation':profile.designation,'period':str(obj.period)},attendance_snapshot=packed(attendance),gross=gross,deduction_total=deduction,net=net)
    row=PayrollEntry.objects.filter(run=obj,employee=person).first()
    if row:
        for key,value in values.items():setattr(row,key,value)
        row.version+=1;row.save()
    else:row=PayrollEntry.objects.create(manufacturer=member.manufacturer,run=obj,employee=person,created_by=member.user,**values)
    obj.version+=1;obj.save();audit(member,'entries',row,'saved',data['reason']);audit(member,'payroll',obj,'entry_saved',data['reason']);return obj

@transaction.atomic
def act(member,kind,pk,data):
    lock(member);obj=get_object_or_404(scope(member,kind).select_for_update(),pk=pk);version(obj,data);action=data['action']
    if kind=='corrections':
        if obj.status!='submitted':raise ValidationError('This correction already has a decision.')
        if action=='withdraw':
            if obj.employee_id!=member.pk:raise PermissionDenied('Only the requesting employee can withdraw.')
            obj.status='withdrawn'
        elif action in ['approve','reject']:
            if obj.employee_id==member.pk or not ReportingLine.objects.filter(employee__membership_id=obj.employee_id,manager=member,active=True).exists():raise PermissionDenied('An assigned reporting manager other than the employee must decide.')
            obj.status='approved' if action=='approve' else 'rejected';obj.decided_by=member.user;obj.decided_at=timezone.now();obj.decision_note=data['reason']
        else:raise ValidationError('Unsupported correction action.')
    elif kind=='joining':
        admin(member)
        if action!='complete' or obj.status!='draft':raise ValidationError('Only a draft joining case can be completed.')
        for task in obj.checklist:
            if task['required'] and not task['completed']:raise ValidationError('Complete every required checklist task.')
            if task['required'] and task['evidence_category'] and not obj.documents.filter(category=task['evidence_category'],status='verified').exists():raise ValidationError('Verify the required document category: '+task['evidence_category'])
        obj.status='completed';obj.completed_by=member.user;obj.completed_at=timezone.now()
    elif kind=='documents':
        admin(member)
        if obj.joining.status!='draft' or obj.status not in ['pending','verified','rejected']:raise ValidationError('This document cannot be reviewed now.')
        if action not in ['verify','reject','withdraw_file']:raise ValidationError('Choose verify, reject or withdraw.')
        obj.status={'verify':'verified','reject':'rejected','withdraw_file':'withdrawn'}[action];obj.review_note=data['reason'];obj.reviewed_by=member.user;obj.reviewed_at=timezone.now()
    elif kind=='entries':
        admin(member)
        parent=PayrollRun.objects.select_for_update().get(pk=obj.run_id,manufacturer=member.manufacturer)
        if action!='withdraw' or parent.status!='draft' or not obj.included:raise ValidationError('Only included draft payroll entries may be removed.')
        obj.included=False;parent.version+=1;parent.save()
    elif kind=='payroll':
        admin(member)
        if action in ['submit','approve']:
            import calendar
            end=obj.period.replace(day=calendar.monthrange(obj.period.year,obj.period.month)[1])
            for row in obj.entries.filter(included=True).select_related('employee__user'):
                if not row.employee.active or not row.employee.user.is_active:raise ValidationError('An included employee is now inactive; correct this payroll draft.')
                current=list(AttendanceCorrection.objects.filter(employee=row.employee,work_date__range=(obj.period,end),status='approved').values('id','work_date','arrival','departure','decided_by_id','decided_at'))
                if packed(current)!=row.attendance_snapshot.get('approved_corrections'):raise ValidationError('Attendance corrections changed; reopen and recalculate the employee entry before approval.')
                if AttendanceCorrection.objects.filter(employee=row.employee,work_date__range=(obj.period,end),status='submitted').exists():raise ValidationError('Resolve pending attendance corrections before approval.')
        if action=='submit' and obj.status=='draft':
            if not obj.entries.filter(included=True).exists():raise ValidationError('Add at least one employee payroll entry.')
            if AttendanceCorrection.objects.filter(employee_id__in=obj.entries.filter(included=True).values('employee_id'),work_date__year=obj.period.year,work_date__month=obj.period.month,status='submitted').exists():raise ValidationError('Resolve pending attendance corrections before submitting.')
            obj.status='submitted'
        elif action in ['approve','reject'] and obj.status=='submitted':
            if obj.created_by_id==member.user_id or obj.entries.filter(created_by=member.user).exists() or HREvent.objects.filter(manufacturer=member.manufacturer,kind='payroll',record_id=obj.pk,action='entry_saved',actor=member.user).exists():raise PermissionDenied('A different Manufacturer Admin must review payroll; contributors cannot self-approve.')
            obj.status='approved' if action=='approve' else 'rejected';obj.reviewed_by=member.user;obj.reviewed_at=timezone.now()
        elif action=='reopen' and obj.status=='rejected':obj.status='draft';obj.reviewed_by=None;obj.reviewed_at=None
        else:raise ValidationError('Action unavailable for this payroll status.')
    else:raise ValidationError('This record has no actions.')
    obj.version+=1;obj.save();audit(member,kind,obj,action,data['reason'])
    if kind=='entries':audit(member,'payroll',parent,'entry_removed',data['reason'])
    return obj
