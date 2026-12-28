"""Explicit draft prefilling, without live links to mutable master data."""
from django.shortcuts import get_object_or_404
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from core.business_views import membership
from ManufacturingMasters.models import Item, Party
from .serializers import DocumentInput, LineInput


class MasterDefaultsAPI(GenericAPIView):
    def get(self, request, tenant, kind, pk):
        member = membership(request.user, tenant)
        if member.role != 'admin':
            raise PermissionDenied('Manufacturer Admin required to prepare commercial drafts.')
        if request.query_params:
            raise ValidationError('Choose a master record without additional filters.')
        if kind == 'customer':
            record = get_object_or_404(Party, manufacturer=member.manufacturer, pk=pk,
                                      active=True, kind__in=['customer', 'both'])
            values = {'customer_name': record.legal_name or record.name,
                      'contact_person': record.contact_person, 'customer_email': record.email,
                      'customer_phone': record.phone, 'customer_gstin': record.gstin,
                      'billing_address': record.billing_address, 'shipping_address': record.shipping_address,
                      'payment_terms': record.payment_terms}
            serializer = DocumentInput(data=values, partial=True)
        elif kind == 'item':
            record = get_object_or_404(Item, manufacturer=member.manufacturer, pk=pk, active=True)
            values = {'description': record.name, 'specifications': record.specifications,
                      'hsn_code': record.hsn_code, 'unit': record.unit,
                      'tax_percent': format(record.tax_percent, '.2f')}
            serializer = LineInput(data=values, partial=True)
        else:
            raise ValidationError('Choose customer or item defaults.')
        # Validate the commercial field limits too; never silently truncate a master.
        serializer.is_valid(raise_exception=True)
        response = Response({'id': record.pk, 'code': record.code, 'name': record.name,
                             'version': record.version, 'item_type':getattr(record,'item_type',None), 'supply_route':getattr(record,'supply_route',None), 'defaults': values})
        response['Cache-Control'] = 'private, no-store'
        return response
