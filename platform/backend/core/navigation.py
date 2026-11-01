"""Canonical navigation and existing role capabilities; no superuser business bypass."""
from urllib.parse import urlencode
from django.views.decorators.cache import never_cache

from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .business_views import membership
from .models import Membership


from .permissions import capabilities, effective_rules


# id, label, route, workspace view or module section, icon (fixed trusted glyph).
GROUPS = (
    ('Workspace', (('overview', 'Overview', '/', 'overview', '◫'),)),
    ('Enquiry & Quotation (CRM)', (
        ('commercial', 'Enquiries', '/commercial/', 'enquiry', '▤'),
        ('commercial', 'Quotations', '/commercial/', 'quotation', '▤'))),
    ('Sales (ERP)', (
        ('commercial', 'Sales orders', '/commercial/', 'sales_order', '▤'),
        ('orders', 'Order tracker', '/', 'orders', '≡'))),
    ('Manufacturing', (
        ('masters', 'Items & materials', '/masters/', 'items', '▦'),
        ('masters', 'Customers & suppliers', '/masters/', 'parties', '◇'),
        ('engineering', 'Drawings & BOM', '/engineering/', '', '⌑'),
        ('production', 'Production & quality', '/production/', '', '⚒'))),
    ('Supply & delivery', (
        ('supply', 'Purchasing & inventory', '/supply/', '', '▣'),
        ('fulfilment', 'Packing & fulfilment', '/fulfilment/', '', '□'),
        ('shipments', 'Shipments & delivery', '/shipments/', '', '→'),
        ('reports', 'Manufacturing reports', '/reports/', '', '▥'))),
    ('People & workplace', (
        ('people', 'People & reporting', '/people/', '', '♧'),
        ('requests', 'Requests & approvals', '/requests/', '', '✓'),
        ('workplaces', 'Workplaces & GPS', '/workplaces/', '', '⌖'),
        ('attendance', 'Attendance', '/attendance/', '', '◷'))),
    ('Finance', (
        ('accounting', 'Accounting setup', '/accounting/', '', '⚙'),
        ('journals', 'Journal drafts', '/journals/', '', '▤'),
        ('reviews', 'Journal reviews', '/accounting-reviews/', '', '✓'),
        ('posting', 'Posting & reversals', '/manual-posting/', '', '⇄'),
        ('ledger', 'Financial ledger', '/financial-ledger/', '', '▥'))),
    ('Company & account', (
        ('settings', 'Company profile & branding', '/', 'settings', '⚙'),
        ('permissions', 'Roles & permissions', '/permissions/', '', '⌘'),
        ('workflows', 'Workflow routes', '/', 'workflows', '⇢'),
        ('access', 'Subscription & access', '/access/', '', '◈'),
        ('notifications', 'Notifications', '/notifications/', '', '◉'),
        ('security', 'Sign-in & recovery', '/security/', '', '⌘'))),
)
PLATFORM_GROUPS = (
    ('Platform administration', (
        ('overview', 'Overview', '/', 'overview', '◫'),
        ('manufacturers', 'Manufacturers', '/', 'manufacturers', '▦'),
        ('accounts', 'Manufacturer accounts', '/', 'accounts', '♧'),
        ('workflows', 'Workflow routes', '/', 'workflows', '⇢'),
        ('settings', 'Manufacturer branding', '/', 'settings', '⚙'),
        ('permissions', 'Roles & permissions', '/permissions/', '', '⌘'),
        ('access', 'Subscriptions & access', '/access/', '', '◈'))),
    ('Account', (('security', 'Sign-in & recovery', '/security/', '', '⌘'),)),
)


def menu(role, slug='', rules=None):
    groups = []
    for label, entries in PLATFORM_GROUPS if role == 'platform' else GROUPS:
        items = []
        for module, title, route, section, icon in entries:
            grants = {'read': True, 'manage': module in {'manufacturers', 'accounts', 'settings', 'access', 'permissions'},
                'scope': 'platform_configuration'} if role == 'platform' else capabilities(role, module)
            if rules is not None and role != 'platform':
                grants.update(rules.get(module, {'read': False, 'manage': False, 'export': False}))
            if not grants['read']:
                continue
            query = {'manufacturer': slug} if slug else {}
            if section:
                query['view' if route == '/' else 'section'] = section
            items.append({'id': module + (':' + section if section else ''), 'module': module,
                'label': title, 'href': route + ('?' + urlencode(query) if query else ''),
                'icon': icon, 'permissions': grants})
        if items:
            groups.append({'label': label, 'items': items})
    return groups


@api_view(['GET'])
@never_cache
def navigation(request):
    if set(request.query_params) - {'manufacturer'} or len(request.query_params.getlist('manufacturer')) > 1:
        raise ValidationError('Use one manufacturer filter only.')
    slug = request.query_params.get('manufacturer', '')
    if len(slug) > 50:
        raise ValidationError('Invalid manufacturer.')
    if request.user.is_superuser:
        # Platform administrators configure companies; they do not inherit business access.
        role = 'platform'
    else:
        if not slug:
            from PlatformAccess.access import allowed
            members = Membership.objects.filter(user=request.user, active=True, manufacturer__active=True).select_related('manufacturer').order_by('manufacturer__name')
            slug = next((m.manufacturer.slug for m in members if allowed(m.manufacturer)), '')
        if not slug:
            return Response({'role': 'unassigned', 'manufacturer': '', 'groups': menu('unassigned')})
        member = membership(request.user, slug)
        role = member.role
        return Response({'role': role, 'manufacturer': slug, 'groups': menu(role, slug, effective_rules(member))})
    return Response({'role': role, 'manufacturer': slug, 'groups': menu(role, slug)})
