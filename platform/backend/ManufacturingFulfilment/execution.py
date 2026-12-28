"""Order execution quantities, explicit service acceptance and delivery reconciliation."""
from decimal import Decimal
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder, OrderEvent
from .models import ServiceAcceptance, DeliveryLine

ZERO = Decimal('0')

def service_quantity(line):
    facts = line.service_acceptances.aggregate(
        accepted=Sum('quantity', filter=Q(reversal_of__isnull=True)),
        reversed=Sum('quantity', filter=Q(reversal_of__isnull=False)))
    return (facts['accepted'] or ZERO) - (facts['reversed'] or ZERO)

def order_rows(order):
    from .services import committed
    from ManufacturingEngineering.models import Package
    from ManufacturingProduction.models import Job
    rows=[]
    for line in order.items.select_related('item').order_by('position'):
        accepted = service_quantity(line) if line.fulfilment_route=='service' else DeliveryLine.objects.filter(manufacturer=order.manufacturer,pack_line__order_line=line).aggregate(q=Sum('accepted_quantity'))['q'] or ZERO
        rows.append({'id':line.pk, 'position':line.position,'description':line.description,
            'route':line.fulfilment_route,'item_id':line.item_id,'unit':line.unit,
            'quantity':str(line.quantity),'accepted':str(accepted),
            'remaining':str(max(ZERO,line.quantity-accepted)),
            'packed':str(committed(line.packed_lines.all())) if line.fulfilment_route!='service' else '0',
            'engineering':list(Package.objects.filter(manufacturer=order.manufacturer,order_line=line).values('id','reference','status')),
            'production':list(Job.objects.filter(manufacturer=order.manufacturer,order_line=line,parent_material__isnull=True).values('id','reference','status'))})
    return rows

def reconcile_delivery(order, user):
    if not order.tracking_order_id:return
    tracker=WorkOrder.objects.select_for_update().get(manufacturer=order.manufacturer,pk=order.tracking_order_id)
    candidates=[i for i,s in enumerate(tracker.stages) if any(word in s.lower() for word in ['delivery','delivered'])]
    if not candidates:return
    target=candidates[0]
    rows=order_rows(order)
    complete=bool(rows) and all(Decimal(row['remaining'])==0 for row in rows)
    stage=target if complete and tracker.stage_index<target else max(0,target-1) if not complete and tracker.stage_index>=target else tracker.stage_index
    if stage!=tracker.stage_index:
        previous=tracker.stages[tracker.stage_index]
        tracker.stage_index=stage;tracker.revision+=1;tracker.save()
        OrderEvent.objects.create(order=tracker,actor=user,previous_stage=previous,stage=tracker.stages[stage])

def validate_acceptance(order, values):
    line=values['order_line'];source=values.get('reversal_of')
    if line.document_id!=order.pk or line.manufacturer_id!=order.manufacturer_id or line.fulfilment_route!='service':
        raise ValidationError({'order_line':'Choose a service line from this confirmed sales order.'})
    if values['occurred_at']>timezone.now():raise ValidationError({'occurred_at':'Acceptance cannot be future-dated.'})
    if values['occurred_at'].date()<order.document_date:raise ValidationError({'occurred_at':'Acceptance cannot predate the sales order.'})
    if source:
        if source.order_line_id!=line.pk or source.manufacturer_id!=order.manufacturer_id or source.reversal_of_id or ServiceAcceptance.objects.filter(reversal_of=source).exists():
            raise ValidationError({'reversal_of':'Choose an unreversed acceptance for the same line.'})
        if values['quantity']!=source.quantity:raise ValidationError({'quantity':'A correction must reverse the original acceptance exactly.'})
        if values['occurred_at']<source.occurred_at:raise ValidationError({'occurred_at':'Correction cannot predate acceptance.'})
    elif values['quantity']>line.quantity-service_quantity(line):
        raise ValidationError({'quantity':'Acceptance exceeds the remaining service quantity.'})
