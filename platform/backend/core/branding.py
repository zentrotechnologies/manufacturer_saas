import io
import uuid
import warnings
from PIL import Image, UnidentifiedImageError
from django.core.files.base import ContentFile
from django.http import FileResponse, JsonResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from .models import Manufacturer
from .serializers import ManufacturerInput
from .business_views import membership


def public_data(tenant):
    return {'name': tenant.name, 'slug': tenant.slug, 'primary_color': tenant.primary_color,
        'brand_tagline': tenant.brand_tagline,
        'logo_url': f'/branding/{tenant.slug}/logo/' if tenant.logo else '',
        'login_url': f'/m/{tenant.slug}/login/'}


def profile_data(tenant):
    return {**ManufacturerInput(tenant).data, **public_data(tenant), 'id': tenant.pk}


def public_brand(request, tenant):
    item = get_object_or_404(Manufacturer, slug=tenant, active=True)
    return JsonResponse({'data': public_data(item)})


def logo(request, tenant):
    item = get_object_or_404(Manufacturer, slug=tenant, active=True)
    if not item.logo:
        raise Http404()
    try:
        response = FileResponse(item.logo.open('rb'), content_type='image/png')
    except FileNotFoundError:
        raise Http404()
    response['Cache-Control'] = 'no-cache'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def editable_tenant(request, slug):
    if request.user.is_superuser:
        return get_object_or_404(Manufacturer, slug=slug)
    member = membership(request.user, slug)
    if member.role != 'admin':
        raise PermissionDenied('Manufacturer Admin required.')
    return member.manufacturer


@api_view(['GET', 'PATCH'])
def profile(request, tenant):
    item = editable_tenant(request, tenant)
    if request.method == 'PATCH':
        allowed = set(ManufacturerInput.Meta.fields) - {'slug', 'active'}
        unknown = set(request.data) - allowed - {'logo'}
        if unknown:
            raise ValidationError({'detail': 'These fields cannot be changed here: ' + ', '.join(sorted(unknown))})
        prepared = prepare_logo(request.FILES['logo']) if 'logo' in request.FILES else None
        values = {key: value for key, value in request.data.items() if key != 'logo'}
        data = ManufacturerInput(item, data=values, partial=True)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            data.save()
            if prepared:
                item.logo.save(prepared.name, prepared)
    return Response(profile_data(item))


@api_view(['POST', 'DELETE'])
def upload_logo(request, tenant):
    item = editable_tenant(request, tenant)
    if request.method == 'DELETE':
        # Keep old files for recovery; detach only the current logo reference.
        item.logo = ''
        item.save(update_fields=['logo'])
        return Response(profile_data(item))
    prepared = prepare_logo(request.FILES.get('logo'))
    item.logo.save(prepared.name, prepared)
    return Response(profile_data(item))


def prepare_logo(upload):
    if not upload or upload.size > 2 * 1024 * 1024:
        raise ValidationError({'logo': 'Choose a PNG, JPEG or WebP image up to 2 MB.'})
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            image = Image.open(upload)
            if image.format not in ('PNG', 'JPEG', 'WEBP'):
                raise ValueError()
            if image.width < 32 or image.height < 32 or image.width > 4096 or image.height > 4096:
                raise ValueError()
            image.load()
            image = image.convert('RGBA')
            image.thumbnail((768, 768))
            output = io.BytesIO()
            image.save(output, format='PNG')
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError({'logo': 'Use a valid PNG, JPEG or WebP image, 32–4096 pixels per side. SVG files are not supported.'})
    return ContentFile(output.getvalue(), name=f'{uuid.uuid4().hex}.png')
