"""Restricted read-only master choices for preparing commercial documents."""
from django.db.models import Q
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView

from core.business_views import membership
from core.common import page
from core.permissions import require_capability
from ManufacturingMasters.models import Item, Party


class CommercialMasterLookupAPI(GenericAPIView):
    def get(self, request, tenant, kind):
        member = membership(request.user, tenant)
        # The lookup is part of a draft-edit operation, not a Masters grant.
        require_capability(member, 'commercial', writing=True)
        if kind == 'parties':
            records = Party.objects.filter(
                manufacturer_id=member.manufacturer_id, active=True,
                kind__in=['customer', 'both'],
            )
        elif kind == 'items':
            records = Item.objects.filter(
                manufacturer_id=member.manufacturer_id, active=True,
            )
        else:
            raise ValidationError({'kind': 'Choose items or parties.'})

        search = request.query_params.get('search', '').strip()
        if len(search) > 200:
            raise ValidationError({'search': 'Use at most 200 characters.'})
        if search:
            records = records.filter(Q(code__icontains=search) | Q(name__icontains=search))
        # Do not expose the full master serializer, vendor-only rows, or inactive records.
        response = page(request, records.only('id', 'code', 'name').order_by('name', 'id'),
                        lambda row: {'id': row.pk, 'code': row.code, 'name': row.name})
        response['Cache-Control'] = 'private, no-store'
        return response
