"""Manufacturer module permissions shared by navigation and API guards."""
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

# Employee requests/people/attendance have additional row-level service guards.
# Manager authority comes from assigned reporting lines, not an invented role.
READ_MODULES = frozenset({'overview', 'orders', 'workflows', 'masters', 'commercial',
    'engineering', 'supply', 'production', 'fulfilment', 'shipments', 'people',
    'requests', 'workplaces', 'attendance', 'notifications', 'reports', 'security'})
ADMIN_MODULES = READ_MODULES | {'settings', 'accounts', 'access', 'accounting',
    'journals', 'reviews', 'ledger', 'posting', 'permissions'}
MANAGE_MODULES = frozenset({'orders', 'masters', 'commercial', 'engineering',
    'supply', 'production', 'fulfilment', 'shipments', 'people', 'requests',
    'workplaces', 'settings', 'accounts', 'accounting', 'journals', 'reviews', 'posting', 'notifications', 'permissions'})


def capabilities(role, module):
    read = module in (ADMIN_MODULES if role == 'admin' else READ_MODULES if role == 'employee' else ())
    return {'read': read, 'manage': read and role == 'admin' and module in MANAGE_MODULES,
            'export': read and role == 'admin' and module == 'reports',
            'self_service': read and module in {'requests', 'attendance', 'notifications'},
            'approve_assigned_requests': read and module == 'requests',
            'scope': 'assigned_records' if role == 'employee' and module in {'people', 'requests', 'attendance', 'notifications', 'security'} else 'manufacturer'}


def role_rules(role):
    return {module: {action: capabilities(role, module)[action] for action in ('read', 'manage', 'export')}
            for module in sorted(ADMIN_MODULES)}


def effective_rules(member):
    from .permission_models import RolePermissionPolicy, ManufacturerEntitlement
    defaults = role_rules(member.role)
    policy = RolePermissionPolicy.objects.filter(manufacturer_id=member.manufacturer_id, role=member.role).first()
    if policy:
        # Saved policies can narrow existing authority, never expand it.
        for module, actions in defaults.items():
            for action in actions:
                actions[action] = actions[action] and policy.rules.get(module, {}).get(action, False) is True
    if member.assigned_role_id:
        custom = member.assigned_role
        defaults = {module: {action: bool(custom.active and custom.manufacturer_id == member.manufacturer_id
            and custom.rules.get(module, {}).get(action) is True and role_rules('admin')[module][action]
            and not (action == 'manage' and module not in {'orders','masters','commercial','engineering','supply','production','fulfilment','shipments'}))
            for action in ('read', 'manage', 'export')} for module in ADMIN_MODULES}
        # Company administration and employee reactivation are never delegated by custom roles.
        for module in ('permissions', 'accounts', 'settings', 'access'):
            defaults[module] = {action: False for action in ('read', 'manage', 'export')}
        for module in ('overview','security'):
            defaults[module] = role_rules('employee')[module]
    ceiling = ManufacturerEntitlement.objects.filter(manufacturer_id=member.manufacturer_id).first()
    if ceiling:
        for module, actions in defaults.items():
            for action in actions:
                # Personal security and owner access administration cannot be locked out.
                if module == 'security' or (module == 'permissions' and member.role == 'admin' and not member.assigned_role_id):
                    continue
                actions[action] = actions[action] and ceiling.rules.get(module, {}).get(action) is True
    return defaults


def member_capabilities(member, module):
    grants = capabilities(member.role, module)
    grants.update(effective_rules(member).get(module, {'read': False, 'manage': False, 'export': False}))
    return grants


def require_capability(member, module, *, writing=False, exporting=False):
    grants = member_capabilities(member, module)
    if not grants['read'] or (writing and not grants['manage']) or (exporting and not grants['export']):
        raise PermissionDenied('Your manufacturer role does not permit this action.')


class ModulePermission(BasePermission):
    """Additional DRF gate; existing record/action guards remain authoritative."""
    def has_permission(self, request, view):
        from .business_views import membership
        match = request.resolver_match
        tenant = match.kwargs.get('tenant') if match else None
        if not tenant:
            return True
        path = request.path
        prefixes = {'Commercial': 'commercial', 'Masters': 'masters', 'Engineering': 'engineering',
            'Supply': 'supply', 'Production': 'production', 'Fulfilment': 'fulfilment',
            'People': 'people', 'Attendance': 'attendance', 'Requests': 'requests',
            'Notifications': 'notifications', 'Reports': 'reports', 'Accounting': 'accounting'}
        parts = path.strip('/').split('/')
        module = prefixes.get(parts[1]) if len(parts) > 2 else None
        if module == 'fulfilment' and any(part in ('shipments', 'shipping-planning', 'deliveries', 'returns') for part in parts[3:]):
            module = 'shipments'
        if module == 'attendance' and 'workplaces' in parts:
            module = 'workplaces'
        if module == 'accounting':
            segment = parts[3] if len(parts) > 3 else ''
            module = {'journals': 'journals', 'reviews': 'reviews', 'review-policies': 'reviews',
                'reviewer-choices': 'reviews', 'ledger': 'ledger'}.get(segment, 'accounting')
            if segment == 'journals' and parts[-1] == 'review':
                module = 'reviews'
            if segment == 'ledger' and ('posting-policies' in parts or 'posting-reviews' in parts or 'reverse' in parts):
                module = 'posting'
        if len(parts) > 3 and parts[1] == 'workspace':
            module = {'profile': 'settings', 'logo': 'settings', 'accounts': 'accounts',
                'workflows': 'workflows', 'orders': 'orders'}.get(parts[3])
            if request.user.is_superuser:
                return True  # Existing configuration-only view guards still run.
            if module == 'accounts':
                module = 'people'  # Legacy employee creation must obey People permissions too.
        if module is None and len(parts) > 2 and parts[2] == 'orders':
            module = 'orders'
        if module is None:
            return True
        member = membership(request.user, tenant)
        if module == 'people' and 'workforce' in parts:
            require_capability(member, 'people')
            return True  # HR endpoints apply their own admin/owner/assigned-manager guards.
        write_modules = {'masters', 'commercial', 'engineering', 'supply', 'production',
            'fulfilment', 'shipments', 'people', 'settings', 'accounts', 'orders', 'workplaces',
            'accounting', 'journals', 'reviews', 'posting'}
        require_capability(member, module, writing=request.method not in ('GET', 'HEAD', 'OPTIONS') and module in write_modules)
        return True


