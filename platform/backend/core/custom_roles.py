"""Tenant-owned roles below a separately controlled platform entitlement."""
from django.db import transaction, connection
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from .models import Manufacturer, Membership
from .permission_models import ManufacturerEntitlement, ManufacturerRole, PermissionChange
from .permission_views import RolePermissionsAPI, validate_rules
from .permissions import role_rules
from .tenancy import set_context
from .common import page
from PlatformAccess.serializers import StrictInput
from core.audit_remarks import audit_remark, require_manual_reason

RESERVED = {'permissions', 'accounts', 'settings', 'access'}
DELEGATED_WRITES = {'orders','masters','commercial','engineering','supply','production','fulfilment','shipments'}


def ceiling(company):
    saved = ManufacturerEntitlement.objects.filter(manufacturer=company).first()
    return saved.rules if saved else role_rules('admin')


def custom_limits(company):
    limits = ceiling(company)
    return {module: {action: bool(value and module not in RESERVED and not (action == 'manage' and module not in DELEGATED_WRITES)) for action, value in row.items()}
            for module, row in limits.items()}


def check_matrix(rules, limits):
    # Reuse action/dependency validation without the built-in role's protected rows.
    if not isinstance(rules, dict) or set(rules) != set(limits):
        raise ValidationError('Supply the complete current permission matrix.')
    for module, row in rules.items():
        if not isinstance(row, dict) or set(row) != {'read', 'manage', 'export'} or any(type(v) is not bool for v in row.values()):
            raise ValidationError(f'{module}: explicit View, Manage and Export are required.')
        if any(row[a] and not limits[module][a] for a in row):
            raise ValidationError(f'{module}: permission exceeds the company entitlement or reserved administration authority.')
        if (row['manage'] or row['export']) and not row['read']:
            raise ValidationError(f'{module}: View is required.')
    dependencies = {'attendance': ['workplaces'], 'journals': ['accounting'],
        'reviews': ['accounting', 'journals'], 'ledger': ['accounting'],
        'posting': ['accounting', 'journals', 'reviews', 'ledger']}
    for module, required in dependencies.items():
        if rules[module]['read'] and any(not rules[k]['read'] for k in required):
            raise ValidationError(f'{module}: enable View for {", ".join(required)}.')
    return rules


class MatrixInput(StrictInput):
    version = serializers.IntegerField(min_value=0)
    rules = serializers.JSONField()
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')


class RoleInput(MatrixInput):
    name = serializers.CharField(max_length=80)
    active = serializers.BooleanField()


class AssignmentInput(StrictInput):
    role_id = serializers.IntegerField(min_value=1, allow_null=True)
    previous_role_id = serializers.IntegerField(min_value=1, allow_null=True)
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')


@method_decorator(never_cache, name='dispatch')
class CompanyAdminAPI(GenericAPIView):
    def company(self):
        if self.request.user.is_superuser:
            company = get_object_or_404(Manufacturer, slug=self.kwargs['tenant'])
            set_context(self.request.user.pk, company.pk)
        else:
            from .business_views import membership
            member = membership(self.request.user, self.kwargs['tenant'])
            if member.role != 'admin' or member.assigned_role_id:
                raise PermissionDenied('Manufacturer Admin required.')
            company = member.manufacturer
        # Serialize entitlement, role revisions and assignments within one company.
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', [f'company-roles:{company.pk}'])
        return company

    def audit(self, company, kind, target, reason, snapshot):
        PermissionChange.objects.create(manufacturer=company, actor=self.request.user,
            actor_label=self.request.user.username, kind=kind, target=target, reason=audit_remark(reason), snapshot=snapshot)

    def matrix(self, company, rules, limits, version, **extra):
        proxy = RolePermissionsAPI()
        proxy.kwargs = {'role': 'admin'}
        result = proxy.record(company, None)
        result.update(rules={m:{a:bool(v and limits[m][a]) for a,v in row.items()} for m,row in rules.items()}, limits=limits, protected=[], version=version, configured=version>0, **extra)
        if extra.get('editable'): result['protected']=['overview','security','permissions','accounts']
        elif 'active' in extra:
            result['protected']=['overview','security']
            for module in ('overview','security'): result['rules'][module]=role_rules('employee')[module]
        return result


class EntitlementAPI(CompanyAdminAPI):
    def get(self, request, **kwargs):
        company = self.company()
        saved = ManufacturerEntitlement.objects.filter(manufacturer=company).first()
        return Response(self.matrix(company, ceiling(company), role_rules('admin'), saved.version if saved else 0,
            editable=request.user.is_superuser))

    @transaction.atomic
    def post(self, request, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied('Only Zentro can change company entitlements.')
        company = self.company()
        values = MatrixInput(data=request.data); values.is_valid(raise_exception=True)
        data = values.validated_data
        rules = validate_rules('admin', data['rules'])
        saved = ManufacturerEntitlement.objects.select_for_update().filter(manufacturer=company).first()
        if data['version'] != (saved.version if saved else 0):
            return Response({'detail': 'Company entitlement changed. Reload before saving.'}, status=409)
        if saved:
            saved.rules = rules; saved.version += 1; saved.save()
        else:
            saved = ManufacturerEntitlement.objects.create(manufacturer=company, rules=rules)
        self.audit(company, 'entitlement', saved.pk, data['reason'], {'rules':rules, 'version':saved.version})
        return self.get(request, **kwargs)


class RolesAPI(CompanyAdminAPI):
    def record(self, role):
        return {'id': role.pk, 'name': role.name, 'active': role.active, 'version':role.version, 'rules': role.rules}

    def get(self, request, **kwargs):
        company = self.company()
        if 'pk' in kwargs:
            role = get_object_or_404(ManufacturerRole, manufacturer=company, pk=kwargs['pk'])
            return Response(self.matrix(company, role.rules, custom_limits(company), role.version,
                id=role.pk, name=role.name, active=role.active))
        if request.query_params.get('template') == '1':
            limits = custom_limits(company)
            blank = {m:{a:bool(m in ('overview','security') and a=='read') for a in row} for m,row in limits.items()}
            return Response(self.matrix(company, blank, limits, 0, name='', active=True))
        rows = ManufacturerRole.objects.filter(manufacturer=company).order_by('name', 'id')
        if request.query_params.get('active') == 'true': rows = rows.filter(active=True)
        query = request.query_params.get('search', '').strip()
        if query: rows = rows.filter(name__icontains=query)
        return page(request, rows, self.record)

    @transaction.atomic
    def post(self, request, **kwargs):
        company = self.company()
        if request.user.is_superuser:
            raise PermissionDenied('Custom roles are managed by the Manufacturer Admin.')
        values = RoleInput(data=request.data); values.is_valid(raise_exception=True)
        data = values.validated_data
        rules = check_matrix(data['rules'], custom_limits(company))
        for module in ('overview','security'):
            if rules[module] != role_rules('employee')[module]:
                raise ValidationError('Overview and personal security access remain protected.')
        role = get_object_or_404(ManufacturerRole.objects.select_for_update(), manufacturer=company, pk=kwargs['pk']) if 'pk' in kwargs else None
        if data['version'] != (role.version if role else 0):
            return Response({'detail':'Role changed. Reload before saving.'}, status=409)
        if role and role.active and not data['active']:
            require_manual_reason(data['reason'], 'deactivate this role')
        name = data['name'].strip()
        if name.casefold() in {'admin','employee','manufacturer admin','zentro super admin'}:
            raise ValidationError('Choose a distinct department or business role name.')
        duplicates = ManufacturerRole.objects.filter(manufacturer=company, name__iexact=name)
        if role: duplicates = duplicates.exclude(pk=role.pk)
        if duplicates.exists(): raise ValidationError('This manufacturer already has a role with that name.')
        if role:
            role.name=name; role.active=data['active']; role.rules=rules; role.version+=1; role.save()
        else:
            role=ManufacturerRole.objects.create(manufacturer=company,name=name,active=data['active'],rules=rules)
        self.audit(company,'role',role.pk,data['reason'],self.record(role))
        return Response(self.matrix(company,role.rules,custom_limits(company),role.version,
            id=role.pk,name=role.name,active=role.active),status=200 if 'pk' in kwargs else 201)


class RoleMembersAPI(CompanyAdminAPI):
    def get(self, request, **kwargs):
        company=self.company()
        rows=Membership.objects.filter(manufacturer=company,role='employee').select_related('user','assigned_role').order_by('user__username','id')
        if request.query_params.get('search'): rows=rows.filter(user__username__icontains=request.query_params['search'])
        return page(request,rows,lambda m:{'id':m.pk,'username':m.user.username,'active':m.active,
            'role_id':m.assigned_role_id,'role_name':m.assigned_role.name if m.assigned_role_id else 'Employee (default)'})

    @transaction.atomic
    def post(self,request,**kwargs):
        company=self.company()
        if request.user.is_superuser: raise PermissionDenied('Role assignments are managed by the Manufacturer Admin.')
        values=AssignmentInput(data=request.data);values.is_valid(raise_exception=True);data=values.validated_data
        member=get_object_or_404(Membership.objects.select_for_update(),manufacturer=company,role='employee',pk=kwargs['pk'])
        if member.assigned_role_id != data['previous_role_id']:
            return Response({'detail':'Employee assignment changed. Reload before assigning.'},status=409)
        role=get_object_or_404(ManufacturerRole,manufacturer=company,active=True,pk=data['role_id']) if data['role_id'] else None
        previous=member.assigned_role_id;member.assigned_role=role;member.save(update_fields=['assigned_role'])
        self.audit(company,'assignment',member.pk,data['reason'],{'previous_role_id':previous,'role_id':member.assigned_role_id})
        return Response({'detail':'Role assignment saved.'})


class PermissionChangesAPI(CompanyAdminAPI):
    def get(self,request,**kwargs):
        company=self.company()
        return page(request,PermissionChange.objects.filter(manufacturer=company).order_by('-id'),
            lambda e:{'id':e.pk,'actor':e.actor_label,'kind':e.kind,'target':e.target,'reason':e.reason,'snapshot':e.snapshot,'created_at':e.created_at})
