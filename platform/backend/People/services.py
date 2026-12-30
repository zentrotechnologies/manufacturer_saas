import json
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from PlatformAccess.services import Conflict
from Identity.models import Contact
from Identity.services import revoke_user_proofs
from core.models import Manufacturer,Membership
from .models import Profile,ReportingLine,Event
from core.audit_remarks import audit_remark, require_manual_reason

FIELDS=['employee_code','department','designation','work_location','employment_type','joined_on','notes']


def mobile(user):
    return Contact.objects.filter(user=user).values_list('mobile',flat=True).first() or ''


def can_edit_identity(profile,actor):
    user=profile.membership.user
    return (not user.is_superuser and not user.is_staff and Membership.objects.filter(user=user).count()==1
        and (profile.membership.role=='employee' or user.pk==actor.pk))


def record(profile,actor=None):
    member=profile.membership;user=member.user
    result={'id':profile.pk,'membership_id':member.pk,'username':user.username,'first_name':user.first_name,'email':user.email,
        'mobile':mobile(user),'role':member.role,'membership_active':member.active,'account_active':user.is_active,
        'active':member.active and user.is_active,'version':profile.version,**{k:getattr(profile,k) for k in FIELDS},
        'setup_required':not bool(profile.employee_code and profile.department and profile.designation and profile.employment_type),
        'identity_editable':can_edit_identity(profile,actor) if actor else False,
        'can_change_status':member.role=='employee' and not user.is_superuser and not user.is_staff,
        'manager_count':profile.reporting_lines.filter(active=True).count(),
        'direct_reports':ReportingLine.objects.filter(manager=member,active=True).count()}
    if actor and actor.pk!=user.pk and not Membership.objects.filter(user=actor,manufacturer=profile.manufacturer,active=True,role='admin').exists():
        result.update(mobile='',notes='',identity_editable=False)
    return result


def audit(profile,actor,action,reason,before=None,extra=None):
    snapshot={'after':record(profile,actor),'actor_identity':{'id':actor.pk,'username':actor.username,'name':actor.first_name}}
    if extra:snapshot['after'].update(extra)
    if before is not None:snapshot['before']=before
    reason=audit_remark(reason)
    Event.objects.create(manufacturer=profile.manufacturer,employee=profile,actor=actor,action=action,reason=reason,
        snapshot=json.loads(json.dumps(snapshot,cls=DjangoJSONEncoder)))


def lock(profile,version):
    # All changes for one manufacturer serialize. Identity operations share user-first locks.
    Manufacturer.objects.select_for_update().get(pk=profile.manufacturer_id)
    get_user_model().objects.select_for_update().get(pk=profile.membership.user_id)
    profile=Profile.objects.select_for_update().select_related('membership__user','manufacturer').get(pk=profile.pk)
    if profile.version!=version:raise Conflict('Employee record changed. Reload before saving.')
    return profile


def confirm(actor,password):
    if not actor.check_password(password):raise ValidationError({'operator_password':'Your current password is incorrect.'})


@transaction.atomic
def create(tenant,actor,data):
    Manufacturer.objects.select_for_update().get(pk=tenant.pk)
    user=get_user_model().objects.create_user(username=data['username'],email=data['email'],password=data['password'],first_name=data['first_name'])
    member=Membership.objects.create(manufacturer=tenant,user=user,role='employee')
    profile,_=Profile.objects.get_or_create(membership=member,defaults={'manufacturer':tenant})
    for key in FIELDS:setattr(profile,key,data[key])
    profile.save()
    Contact.objects.update_or_create(user=user,defaults={'mobile':data['mobile']})
    profile.membership=member
    audit(profile,actor,'created',data['reason'])
    return profile


@transaction.atomic
def edit(profile,actor,data):
    profile=lock(profile,data['version']);user=profile.membership.user
    before=record(profile,actor)
    identity_changed=(data['first_name'],data['email'],data['mobile'])!=(user.first_name,user.email,before['mobile'])
    if identity_changed and not can_edit_identity(profile,actor):
        raise PermissionDenied('Shared or protected account identity must be managed by the platform administrator.')
    if (data['email'],data['mobile'])!=(user.email,before['mobile']):confirm(actor,data.get('operator_password',''))
    if identity_changed:
        user.first_name=data['first_name'];user.email=data['email'];user.save(update_fields=['first_name','email'])
        Contact.objects.update_or_create(user=user,defaults={'mobile':data['mobile']})
    for key in FIELDS:setattr(profile,key,data[key])
    profile.version+=1;profile.save()
    audit(profile,actor,'profile_updated',data['reason'],before)
    return profile


def employee_only(profile):
    if profile.membership.role!='employee' or profile.membership.user.is_superuser or profile.membership.user.is_staff:
        raise PermissionDenied('This action is for manufacturer employees, not protected administrator accounts.')


@transaction.atomic
def lifecycle(profile,actor,data):
    profile=lock(profile,data['version']);employee_only(profile);confirm(actor,data['operator_password'])
    before=record(profile,actor);member=profile.membership
    desired=data['action']=='reactivate'
    if member.active==desired:raise ValidationError({'action':'Employee already has this membership state.'})
    if desired and not member.user.is_active:raise ValidationError({'action':'The global account is blocked. Contact platform administration before restoring this membership.'})
    member.active=desired;member.save(update_fields=['active'])
    revoke_user_proofs([member.user_id])
    if not desired:
        now=timezone.now()
        lines=list(ReportingLine.objects.filter(manufacturer=profile.manufacturer,active=True).filter(Q(employee=profile)|Q(manager=member)))
        affected=set()
        for line in lines:
            line.active=False;line.ended_at=now;line.save(update_fields=['active','ended_at'])
            if line.employee_id!=profile.pk:affected.add(line.employee_id)
        for other in Profile.objects.filter(pk__in=affected).select_related('membership__user','manufacturer').order_by('pk'):
            other.version+=1;other.save()
            audit(other,actor,'manager_removed',data['reason'])
    profile.version+=1;profile.save()
    audit(profile,actor,data['action']+'d',data['reason'],before)
    return profile


@transaction.atomic
def managers(profile,actor,data):
    profile=lock(profile,data['version'])
    if not profile.membership.active:raise ValidationError({'managers':'Reactivate the employee before assigning managers.'})
    chosen=list(Membership.objects.filter(manufacturer=profile.manufacturer,pk__in=data['managers'],active=True,user__is_active=True).select_related('user'))
    if len(chosen)!=len(data['managers']):raise ValidationError({'managers':'All managers must be active members of this manufacturer.'})
    if profile.membership_id in data['managers']:raise ValidationError({'managers':'Employees cannot report to themselves.'})
    graph={}
    for a,b in ReportingLine.objects.filter(manufacturer=profile.manufacturer,active=True).exclude(employee=profile).values_list('employee__membership_id','manager_id'):
        graph.setdefault(a,set()).add(b)
    graph[profile.membership_id]=set(data['managers'])
    queue=list(data['managers']);seen=set()
    while queue:
        node=queue.pop()
        if node==profile.membership_id:raise ValidationError({'managers':'This assignment creates a reporting cycle.'})
        if node in seen:continue
        seen.add(node)
        if len(seen)>1000:raise ValidationError({'managers':'Reporting hierarchy is too large for safe validation.'})
        queue.extend(graph.get(node,[]))
    before=record(profile,actor);before['managers']=list(profile.reporting_lines.filter(active=True).values_list('manager_id',flat=True))
    desired=set(data['managers']);current=set(profile.reporting_lines.filter(active=True).values_list('manager_id',flat=True))
    for line in profile.reporting_lines.filter(active=True).exclude(manager_id__in=desired):
        line.active=False;line.ended_at=timezone.now();line.save(update_fields=['active','ended_at'])
    for member in chosen:
        if member.pk not in current:ReportingLine.objects.create(manufacturer=profile.manufacturer,employee=profile,manager=member,assigned_by=actor)
    profile.version+=1;profile.save();audit(profile,actor,'managers_changed',data['reason'],before,
        {'managers':[{'membership_id':m.pk,'user_id':m.user_id,'username':m.user.username,'name':m.user.first_name} for m in chosen]})
    return profile


@transaction.atomic
def reset_password(profile,actor,data):
    profile=lock(profile,data['version']);employee_only(profile)
    if not can_edit_identity(profile,actor):raise PermissionDenied('A shared account must be reset by platform administration.')
    confirm(actor,data['operator_password']);user=profile.membership.user
    try:validate_password(data['new_password'],user=user)
    except PasswordError as e:raise ValidationError({'new_password':e.messages})
    if user.check_password(data['new_password']):raise ValidationError({'new_password':'Choose a different password.'})
    user.set_password(data['new_password']);user.save(update_fields=['password'])
    revoke_user_proofs([user.pk])
    profile.version+=1;profile.save();audit(profile,actor,'administrator_password_reset',data['reason'])
    return profile
