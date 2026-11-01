"""JSON endpoints for the custom HTML workspace; no admin form dependency."""
import json
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import Manufacturer, Membership, Workflow, WorkOrder
from .business_views import membership, serialize
from .jwt import issue_token, resolve_token
from .serializers import ManufacturerInput, AccountInput
from .common import page
from rest_framework.exceptions import AuthenticationFailed
from .management.commands.seed_manufacturers import BARGE, AIRCARE
from .branding import profile_data, prepare_logo
from PlatformAccess.access import user_allowed, allowed
from .tenancy import set_context


def authentication_error(message, status=400):
    return JsonResponse({'data': {}, 'errors': {'detail': message},
        'response': {'n': 0, 'msg': message, 'status': 'error'}}, status=status)


@require_POST
@csrf_protect
def sign_in(request):
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError()
    except (ValueError, UnicodeDecodeError):
        return authentication_error('Invalid sign-in request.')
    username, password = data.get('username'), data.get('password')
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        return authentication_error('Enter your username and password.')
    identifier = username.strip()
    from Identity.services import password_rate, password_event
    source=request.META.get('REMOTE_ADDR','unknown')
    request._persist_auth_failure=True
    accepted,retry=password_rate(identifier,source)
    if not accepted:
        response=authentication_error(f'Too many sign-in attempts. Try again in {retry} seconds.',status=429)
        response['Retry-After']=str(retry)
        return response
    def reject(message):
        password_event(identifier,source)
        return authentication_error(message)
    candidates = list(get_user_model().objects.filter(
        Q(username__iexact=identifier) | Q(email__iexact=identifier)
    ).values_list('username', flat=True)[:2])
    # Fail closed for ambiguous identities; never pick an arbitrary matching user.
    if len(candidates) != 1:
        return reject('Username or password is incorrect.')
    user = authenticate(request, username=candidates[0], password=password)
    if user is None:
        return reject('Username or password is incorrect.')
    # Share lock ordering with OTP/recovery and recheck credentials after a
    # concurrent reset before issuing any replacement session.
    user=get_user_model().objects.select_for_update().get(pk=user.pk)
    if not user.is_active or not user.check_password(password):
        return reject('Username or password is incorrect.')
    tenant_slug = data.get('manufacturer')
    if tenant_slug is not None and not isinstance(tenant_slug, str):
        return reject('Invalid manufacturer workspace.')
    if tenant_slug and not Membership.objects.filter(user=user, active=True,
            manufacturer__slug=tenant_slug, manufacturer__active=True).exists():
        return reject('This account cannot sign in to this manufacturer workspace.')
    if not user_allowed(user, tenant_slug):
        return reject('Manufacturer access is unavailable. Contact your administrator to check subscription dates, unpaid invoices or account status.')
    token = issue_token(user)
    password_event(identifier,source,user,success=True)
    from .redirects import login_destination
    destination = login_destination(data.get('next'), '/?manufacturer=' + tenant_slug if tenant_slug else '/')
    response = JsonResponse({'redirect': destination, 'token_type': 'Bearer', 'expires_in': settings.JWT_ACCESS_SECONDS,
        'data': {'token': token, 'username': user.username, 'user_id': user.pk, 'redirect': destination},
        'response': {'n': 1, 'msg': 'Login successful', 'status': 'success'}})
    response.set_cookie(settings.JWT_COOKIE_NAME, token, max_age=settings.JWT_ACCESS_SECONDS,
        httponly=True, secure=settings.JWT_COOKIE_SECURE, samesite='Lax')
    return response


@require_POST
@csrf_protect
def sign_out(request):
    token = request.COOKIES.get(settings.JWT_COOKIE_NAME)
    header = request.headers.get('Authorization', '').split()
    if len(header) == 2 and header[0].lower() == 'bearer':
        token = header[1]
    if token:
        try:
            _, session = resolve_token(token)
            session.revoked = True
            session.save(update_fields=['revoked', 'updated_at'])
        except AuthenticationFailed:
            pass
    response = JsonResponse({'redirect': '/accounts/login/', 'data': {},
        'response': {'n': 1, 'msg': 'Logout successful', 'status': 'success'}})
    response.delete_cookie(settings.JWT_COOKIE_NAME, samesite='Lax')
    return response



def configuration_only(request):
    if not request.user.is_superuser or not request.user.is_active:
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('Platform administrator required.')
    set_context(request.user.pk)


def manufacturer_data(item):
    return profile_data(item)


def configuration_manufacturer_data(item):
    from PlatformAccess.access import status
    return {**manufacturer_data(item), 'access_status': status(item)}



def create_account(data, manufacturer):
    user = get_user_model().objects.create_user(username=data['username'], email=data['email'],
        password=data['password'], first_name=data.get('first_name', ''))
    Membership.objects.create(user=user, manufacturer=manufacturer, role=data['role'])
    return user


@api_view(['GET'])
def context(request):
    memberships = Membership.objects.filter(user=request.user, active=True,
        manufacturer__active=True).select_related('manufacturer').order_by('manufacturer__name')
    from .permissions import effective_rules
    from People.models import Profile
    from .tenancy import tenant_scope
    assigned = []
    for member in memberships:
        if allowed(member.manufacturer):
            with tenant_scope(request.user.pk, member.manufacturer_id):
                assigned.append({'manufacturer': manufacturer_data(member.manufacturer), 'role': member.role, 'custom_role': ({'id':member.assigned_role_id,'name':member.assigned_role.name} if member.assigned_role_id else None),
                    'permissions': effective_rules(member),
                    'designation': Profile.objects.filter(manufacturer_id=member.manufacturer_id,membership_id=member.pk).values_list('designation',flat=True).first() or ''})
    return Response({'username': request.user.username, 'name': request.user.first_name or request.user.username,
        'platform_admin': request.user.is_superuser, 'display_name': request.user.get_full_name() or request.user.username,
        'memberships': assigned})


@api_view(['GET', 'POST'])
def manufacturers(request):
    configuration_only(request)
    if request.method == 'GET':
        qs = Manufacturer.objects.order_by('name', 'id')
        query = request.GET.get('search', '').strip()
        if query:
            qs = qs.filter(Q(name__icontains=query) | Q(industry__icontains=query))
        if request.GET.get('status') in ('active', 'inactive'):
            qs = qs.filter(active=request.GET['status'] == 'active')
        return page(request, qs, configuration_manufacturer_data)
    data = ManufacturerInput(data=request.data)
    data.is_valid(raise_exception=True)
    account_data = request.data.get('admin', {})
    if isinstance(account_data, str):
        try:
            account_data = json.loads(account_data)
        except ValueError:
            raise serializers.ValidationError({'admin': 'Invalid administrator details.'})
    account = AccountInput(data=account_data)
    account.is_valid(raise_exception=True)
    template = request.data.get('workflow_template', 'barge')
    if template not in ('barge', 'aircare'):
        raise serializers.ValidationError({'workflow_template': 'Choose a valid manufacturing route.'})
    prepared = prepare_logo(request.FILES['logo']) if 'logo' in request.FILES else None
    try:
        with transaction.atomic():
            tenant = data.save()
            if prepared:
                tenant.logo.save(prepared.name, prepared)
            create_account({**account.validated_data, 'role': 'admin'}, tenant)
            Workflow.objects.create(manufacturer=tenant, name='Manufacturing', stages=BARGE if template == 'barge' else AIRCARE)
    except IntegrityError:
        return Response({'detail': 'Manufacturer or username already exists.'}, status=409)
    return Response(configuration_manufacturer_data(tenant), status=201)


@api_view(['PATCH'])
def manufacturer_update(request, pk):
    configuration_only(request)
    tenant = get_object_or_404(Manufacturer, pk=pk)
    # Slugs are permanent route identifiers after creation.
    if 'slug' in request.data:
        raise serializers.ValidationError({'slug': 'Workspace identifiers cannot be changed.'})
    data = ManufacturerInput(tenant, data=request.data, partial=True)
    data.is_valid(raise_exception=True)
    prepared = prepare_logo(request.FILES['logo']) if 'logo' in request.FILES else None
    data.save()
    if prepared:
        tenant.logo.save(prepared.name, prepared)
    return Response(configuration_manufacturer_data(tenant))


def resolve_tenant(request, slug, configuration=False):
    if configuration and request.user.is_superuser:
        set_context(request.user.pk)
        return get_object_or_404(Manufacturer, slug=slug), 'platform'
    member = membership(request.user, slug)
    return member.manufacturer, member.role


@api_view(['GET'])
def workflows(request, tenant):
    manufacturer, role = resolve_tenant(request, tenant, configuration=True)
    qs = Workflow.objects.filter(manufacturer=manufacturer).order_by('name', '-version', 'id')
    query = request.GET.get('search', '').strip()
    if query:
        qs = qs.filter(name__icontains=query)
    return page(request, qs, lambda w: {'id': w.pk, 'name': w.name, 'version': w.version, 'stages': w.stages})


@api_view(['GET', 'POST'])
def accounts(request, tenant):
    manufacturer, role = resolve_tenant(request, tenant, configuration=True)
    if role not in ('platform', 'admin'):
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('Manufacturer Admin required.')
    if request.method == 'GET':
        qs = Membership.objects.filter(manufacturer=manufacturer).select_related('user').order_by('user__username', 'id')
        query = request.GET.get('search', '').strip()
        if query:
            qs = qs.filter(Q(user__username__icontains=query) | Q(user__email__icontains=query))
        return page(request, qs, lambda m: {'id': m.pk, 'username': m.user.username,
            'email': m.user.email, 'name': m.user.first_name, 'role': m.get_role_display(),
            'active': m.active and m.user.is_active})
    data = AccountInput(data=request.data)
    data.is_valid(raise_exception=True)
    if role != 'platform' and data.validated_data['role'] != 'employee':
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('Only the platform administrator can create manufacturer administrators.')
    try:
        with transaction.atomic():
            user = create_account(data.validated_data, manufacturer)
    except IntegrityError:
        return Response({'detail': 'Username already exists.'}, status=409)
    return Response({'username': user.username}, status=201)


@api_view(['GET'])
def orders(request, tenant):
    member = membership(request.user, tenant)
    qs = WorkOrder.objects.filter(manufacturer=member.manufacturer).order_by('-id')
    query = request.GET.get('search', '').strip()
    if query:
        qs = qs.filter(Q(reference__icontains=query) | Q(customer__icontains=query) | Q(product__icontains=query))
    return page(request, qs, serialize)


@api_view(['GET'])
def summary(request):
    if request.user.is_superuser:
        return Response({'manufacturers': Manufacturer.objects.count(),
            'active': Manufacturer.objects.filter(active=True).count(),
            'administrators': Membership.objects.filter(role='admin', active=True).count(),
            'workflows': Workflow.objects.count()})
    member = membership(request.user, request.GET.get('tenant', ''))
    from .permissions import effective_rules
    permissions = effective_rules(member)
    qs = WorkOrder.objects.filter(manufacturer=member.manufacturer)
    return Response({'orders': qs.count() if permissions['orders']['read'] else None,
        'employees': Membership.objects.filter(manufacturer=member.manufacturer, active=True).count() if permissions['people']['read'] else None,
        'workflows': Workflow.objects.filter(manufacturer=member.manufacturer).count() if permissions['workflows']['read'] else None})
