from copy import deepcopy
from django.db import transaction, connection
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from .business_views import membership
from .models import Manufacturer
from .permission_models import RolePermissionPolicy, RolePermissionEvent
from .permissions import role_rules
from .tenancy import set_context
from .common import page
from PlatformAccess.serializers import StrictInput
from core.audit_remarks import audit_remark, require_manual_reason


PROTECTED = {'overview', 'security', 'permissions', 'accounts'}


def validate_rules(role, rules):
    limits = role_rules(role)
    if not isinstance(rules, dict) or set(rules) != set(limits):
        raise ValidationError({'rules': 'Supply the complete current module matrix; reload before saving.'})
    for module, row in rules.items():
        if not isinstance(row, dict) or set(row) != {'read', 'manage', 'export'} or any(type(v) is not bool for v in row.values()):
            raise ValidationError({'rules': f'{module}: View, Manage and Export must be explicit booleans.'})
        if any(row[action] and not limits[module][action] for action in row):
            raise ValidationError({'rules': f'{module}: this action is outside the existing {role} role authority.'})
        if module in PROTECTED and row != limits[module]:
            raise ValidationError({'rules': f'{module}: account safety and permissions administration remain protected.'})
        if (row['manage'] or row['export']) and not row['read']:
            raise ValidationError({'rules': f'{module}: View access is required before Manage or Export.'})
    dependencies = {'attendance': ['workplaces'], 'journals': ['accounting'], 'reviews': ['accounting', 'journals'],
                    'ledger': ['accounting'], 'posting': ['accounting', 'journals', 'reviews', 'ledger']}
    for module, required in dependencies.items():
        if rules[module]['read'] and any(not rules[name]['read'] for name in required):
            raise ValidationError({'rules': f'{module}: also enable View for {", ".join(required)}.'})
    return rules


class PolicyInput(StrictInput):
    version = serializers.IntegerField(min_value=0)
    rules = serializers.JSONField()
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')


@method_decorator(never_cache, name='dispatch')
class RolePermissionsAPI(GenericAPIView):
    def company(self, locked=False):
        if self.kwargs['role'] not in ('admin', 'employee'):
            raise ValidationError('Choose Manufacturer Admin or Employee. Platform authority is fixed.')
        if self.request.user.is_superuser:
            company = get_object_or_404(Manufacturer, slug=self.kwargs['tenant'])
            set_context(self.request.user.pk, company.pk)
        else:
            member = membership(self.request.user, self.kwargs['tenant'])
            if member.role != 'admin':
                raise PermissionDenied('Manufacturer Admin required to configure permissions.')
            company = member.manufacturer
        if locked:
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                        [f'role-permission:{company.pk}:{self.kwargs["role"]}'])
        return company

    def record(self, company, policy):
        from .navigation import GROUPS
        role = self.kwargs['role']
        limits = role_rules(role)
        from .custom_roles import ceiling
        company_limits = ceiling(company)
        for module, row in limits.items():
            if module in ('security', 'permissions'): continue
            for action in row: row[action] = row[action] and company_limits[module][action]
        groups, seen = [], set()
        for label, entries in GROUPS:
            rows = []
            for module, title, *_ in entries:
                if module in seen:
                    continue
                seen.add(module)
                rows.append({'module': module, 'label': 'Items, customers & suppliers' if module == 'masters' else title})
            if rows:
                groups.append({'label': label, 'items': rows})
        return {'manufacturer': {'slug': company.slug, 'name': company.name}, 'role': role,
            'version': policy.version if policy else 0, 'configured': bool(policy),
            'rules': {m:{a:bool(v and limits[m][a]) for a,v in row.items()} for m,row in (policy.rules if policy else limits).items()}, 'limits': limits,
            'protected': sorted(PROTECTED | {'accounts'}), 'groups': groups,
            'updated_at': policy.updated_at if policy else None}

    def get(self, request, **kwargs):
        company = self.company()
        policy = RolePermissionPolicy.objects.filter(manufacturer=company, role=kwargs['role']).first()
        return Response(self.record(company, policy))

    @transaction.atomic
    def post(self, request, **kwargs):
        company = self.company(locked=True)
        values = PolicyInput(data=request.data)
        values.is_valid(raise_exception=True)
        data = values.validated_data
        rules = validate_rules(kwargs['role'], data['rules'])
        from .custom_roles import ceiling
        company_limits = ceiling(company)
        for module, row in rules.items():
            if module in ('security','permissions','accounts','overview'): continue
            if any(row[action] and not company_limits[module][action] for action in row):
                raise ValidationError('Permission exceeds the company entitlement assigned by Zentro.')
        policy = RolePermissionPolicy.objects.select_for_update().filter(manufacturer=company, role=kwargs['role']).first()
        current = policy.version if policy else 0
        if data['version'] != current:
            return Response({'detail': 'Permissions changed since you opened them. Reload and review the latest version.'}, status=409)
        if policy:
            policy.rules = rules
            policy.version += 1
            policy.save(update_fields=['rules', 'version', 'updated_at'])
        else:
            policy = RolePermissionPolicy.objects.create(manufacturer=company, role=kwargs['role'], rules=rules, version=1)
        RolePermissionEvent.objects.create(manufacturer=company, policy=policy, version=policy.version,
            actor=request.user, actor_label=request.user.username, reason=audit_remark(data['reason']),
            snapshot={'role': policy.role, 'rules': policy.rules, 'version': policy.version})
        return Response(self.record(company, policy))


class RolePermissionHistoryAPI(RolePermissionsAPI):
    http_method_names = ['get', 'head', 'options']

    def get(self, request, **kwargs):
        company = self.company()
        rows = RolePermissionEvent.objects.filter(manufacturer=company, policy__role=kwargs['role']).order_by('-id')
        return page(request, rows, lambda event: {'id': event.pk, 'version': event.version,
            'actor': event.actor_label, 'reason': event.reason, 'snapshot': event.snapshot, 'created_at': event.created_at})
