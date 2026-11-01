"""Manufacturer-scoped operational counts; never financial valuations."""
from django.db.models import Count
from django.utils import timezone
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from core.business_views import membership
from Commercial.models import Document as SalesDocument
from Commercial.services import document_register
from ManufacturingEngineering.models import Package
from ManufacturingSupply.models import Document as SupplyDocument
from ManufacturingProduction.models import Job
from ManufacturingFulfilment.models import Pack, Shipment


class OverviewAPI(GenericAPIView):
    def get(self, request, tenant):
        member = membership(request.user, tenant)
        from core.permissions import effective_rules
        permissions = effective_rules(member)
        if request.query_params:
            raise ValidationError('The operational overview does not accept filters.')
        modules = []
        for key, title, model, path, grouped in [
            ('sales', 'Enquiries & sales', SalesDocument, '/commercial/', True),
            ('engineering', 'Drawings & BOM', Package, '/engineering/', True),
            ('supply', 'Purchasing & stock documents', SupplyDocument, '/supply/', True),
            ('production', 'Production jobs', Job, '/production/', False),
            ('packing', 'Packages', Pack, '/fulfilment/', False),
            ('shipping', 'Shipments & delivery', Shipment, '/shipments/', False),
        ]:
            module = {'sales': 'commercial', 'packing': 'fulfilment', 'shipping': 'shipments'}.get(key, key)
            if not permissions.get(module, {}).get('read'):
                continue
            fields = ['kind', 'status'] if grouped else ['status']
            records=model.objects.filter(manufacturer=member.manufacturer)
            if model is SalesDocument: records=document_register(records)
            counts = list(records.values(*fields).annotate(count=Count('pk')).order_by(*fields))
            modules.append({'key': key, 'title': title, 'path': path,
                            'count': sum(row['count'] for row in counts), 'breakdown': counts})
        response = Response({'modules': modules, 'generated_at': timezone.now(),
                             'description': 'Current saved records by status, including drafts and closed records. '
                                            'Document counts are not quantities, stock values or completion percentages.'})
        response['Cache-Control'] = 'private, no-store'
        return response
