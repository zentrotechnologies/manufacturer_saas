import json
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from PlatformAccess.services import Conflict
from core.models import Manufacturer,Membership
from People.models import ReportingLine
from .models import RequestType,Request,Approver,Event,TypeEvent
from core.audit_remarks import audit_remark, require_manual_reason

FIELDS=['subject','details','start_date','end_date']
def packed(value):return json.loads(json.dumps(value,cls=DjangoJSONEncoder))
def type_record(t):return {'id':t.pk,'name':t.name,'instructions':t.instructions,'dates_required':t.dates_required,'active':t.active,'version':t.version}
def can_decide(obj,member):
    return (obj.status=='submitted' and obj.employee_id!=member.pk
        and obj.approvers.filter(revision=obj.revision,manager=member).exists()
        and ReportingLine.objects.filter(employee__membership_id=obj.employee_id,manager=member,active=True).exists())
def record(obj,member):
    return {'id':obj.pk,'reference':f'REQ-{obj.pk:06d}','employee':obj.employee.user.first_name or obj.employee.user.username,
        'employee_id':obj.employee_id,'request_type':obj.request_type_id,'type_name':obj.type_snapshot.get('name') or obj.request_type.name,
        **{k:getattr(obj,k) for k in FIELDS},'status':obj.status,'revision':obj.revision,'version':obj.version,
        'type_snapshot':obj.type_snapshot,'current_policy':type_record(obj.request_type) if obj.status=='draft' else None,'submitted_at':obj.submitted_at,'decided_at':obj.decided_at,
        'created_at':obj.created_at,'updated_at':obj.updated_at,'own':obj.employee_id==member.pk,
        'can_decide':can_decide(obj,member)}
def audit(obj,member,action,reason,before=None):
    event=Event.objects.create(manufacturer=obj.manufacturer,request=obj,revision=obj.revision,actor=member.user,action=action,reason=audit_remark(reason),
        snapshot=packed({'before':before,'after':record(obj,member),'actor':{'id':member.user_id,'username':member.user.username}}))
    from Notifications.services import notify_request
    notify_request(event)
def lock_factory(member):Manufacturer.objects.select_for_update().get(pk=member.manufacturer_id)
def check_version(obj,data):
    if data.get('version')!=obj.version:raise Conflict('This record changed. Refresh before saving or deciding.')
def owner(obj,member):
    if obj.employee_id!=member.pk:raise PermissionDenied('Only the employee who owns this request can edit or submit it.')

@transaction.atomic
def save_type(member,data,pk=None):
    lock_factory(member)
    obj=get_object_or_404(RequestType.objects.select_for_update(),pk=pk,manufacturer=member.manufacturer) if pk else RequestType(manufacturer=member.manufacturer)
    if pk:
        check_version(obj,data)
        if obj.active and not data['active']:require_manual_reason(data['reason'],'deactivate this request type')
        obj.version+=1
    for k in ['name','instructions','dates_required','active']:setattr(obj,k,data[k])
    obj.save()
    TypeEvent.objects.create(manufacturer=member.manufacturer,request_type=obj,actor=member.user,reason=audit_remark(data['reason']),snapshot=type_record(obj))
    return obj

@transaction.atomic
def save_request(member,data,pk=None):
    lock_factory(member)
    obj=get_object_or_404(Request.objects.select_for_update(of=('self',)).select_related('employee__user','request_type'),pk=pk,manufacturer=member.manufacturer) if pk else Request(manufacturer=member.manufacturer,employee=member)
    before=None
    if pk:
        owner(obj,member);check_version(obj,data)
        if obj.status!='draft':raise ValidationError('Only a draft is editable. Reopen a rejected or withdrawn request to create a new revision.')
        before=record(obj,member);obj.version+=1
    obj.request_type=get_object_or_404(RequestType,pk=data['request_type'],manufacturer=member.manufacturer,active=True)
    for k in FIELDS:setattr(obj,k,data[k])
    obj.save();audit(obj,member,'updated' if pk else 'created',data['reason'],before)
    return obj

@transaction.atomic
def act(member,pk,data):
    lock_factory(member)
    obj=get_object_or_404(Request.objects.select_for_update(of=('self',)).select_related('employee__user','request_type'),pk=pk,manufacturer=member.manufacturer)
    check_version(obj,data);before=record(obj,member);action=data['action']
    if action in ['submit','withdraw','reopen']:owner(obj,member)
    if action=='submit':
        if obj.status!='draft':raise Conflict('Only a draft can be submitted.')
        t=obj.request_type
        if not t.active:raise ValidationError('This request type is inactive. Choose an active type before submitting.')
        if t.dates_required and not (obj.start_date and obj.end_date):raise ValidationError({'start_date':'This request type requires a start and end date.'})
        managers=list(Membership.objects.filter(manufacturer=member.manufacturer,active=True,user__is_active=True,
            id__in=ReportingLine.objects.filter(employee__membership=member,active=True).values('manager_id')).exclude(pk=member.pk).select_related('user').order_by('id'))
        if not managers:raise ValidationError('No active reporting manager is assigned. Ask your Manufacturer Admin to assign one, then submit again.')
        Approver.objects.bulk_create([Approver(manufacturer=member.manufacturer,request=obj,revision=obj.revision,manager=m,
            identity={'id':m.user_id,'username':m.user.username,'name':m.user.first_name}) for m in managers])
        obj.type_snapshot=type_record(t);obj.status='submitted';obj.submitted_at=timezone.now();obj.decided_at=None
    elif action=='withdraw':
        if obj.status!='submitted':raise Conflict('Only a submitted request can be withdrawn.')
        obj.status='withdrawn';obj.decided_at=timezone.now()
    elif action=='reopen':
        if obj.status not in ['rejected','withdrawn']:raise Conflict('Only a rejected or withdrawn request can be reopened.')
        obj.status='draft';obj.revision+=1;obj.type_snapshot={};obj.submitted_at=None;obj.decided_at=None
    else:
        if not can_decide(obj,member):raise PermissionDenied('An active manager captured at submission and still assigned to this employee must decide. Self-approval and administrator bypass are not allowed.')
        obj.status='approved' if action=='approve' else 'rejected';obj.decided_at=timezone.now()
    obj.version+=1;obj.save();audit(obj,member,action,data['reason'],before)
    return obj
