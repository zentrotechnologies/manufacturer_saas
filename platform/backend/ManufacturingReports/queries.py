from datetime import datetime,time,timedelta
from decimal import Decimal
from django.db.models import Sum,F,Q,Value,Subquery,OuterRef,DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from ManufacturingSupply.models import Balance,Movement
from ManufacturingMasters.models import Item
from ManufacturingProduction.models import Reservation,Material,MaterialEntry
from ManufacturingFulfilment.models import PackLine,DeliveryLine,ReturnReceipt,TransitLoss

NUMBER=DecimalField(max_digits=24,decimal_places=3)
def zero():return Value(Decimal('0'),output_field=NUMBER)
def total(qs,group,field):
    return Coalesce(Subquery(qs.order_by().values(group).annotate(amount=Sum(field)).values('amount')[:1],output_field=NUMBER),zero(),output_field=NUMBER)
def bounds(filters):
    tz=timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(filters['start'],time.min),tz),
        timezone.make_aware(datetime.combine(filters['end']+timedelta(days=1),time.min),tz))
def positions(qs,filters,prefix=''):
    for name in ['item','location','lot']:
        value=filters.get(name)
        if value not in [None,'']:qs=qs.filter(**{prefix+name+('_id' if name!='lot' else ''):value})
    if filters.get('balance'):qs=qs.filter(**{prefix.rstrip('_')+'_id' if prefix else 'pk':filters['balance']})
    if filters['search']:
        term=filters['search'];qs=qs.filter(Q(**{prefix+'item__code__icontains':term})|Q(**{prefix+'item__name__icontains':term})|Q(**{prefix+'location__code__icontains':term})|Q(**{prefix+'lot__icontains':term}))
    return qs

def stock(tenant,filters):
    start,end=bounds(filters)
    movement=Movement.objects.filter(manufacturer=tenant,balance_id=OuterRef('pk'))
    qs=positions(Balance.objects.filter(manufacturer=tenant),filters).select_related('item','location').annotate(
        opening=total(movement.filter(created_at__lt=start),'balance_id','quantity'),
        incoming=total(movement.filter(created_at__gte=start,created_at__lt=end,quantity__gt=0),'balance_id','quantity'),
        outgoing=total(movement.filter(created_at__gte=start,created_at__lt=end,quantity__lt=0),'balance_id','quantity'),
        closing=total(movement.filter(created_at__lt=end),'balance_id','quantity'),
        ledger_now=total(movement,'balance_id','quantity'),
        production_held=total(Reservation.objects.filter(manufacturer=tenant,balance_id=OuterRef('pk')),'balance_id','remaining'),
        packing_held=total(PackLine.objects.filter(manufacturer=tenant,balance_id=OuterRef('pk')),'balance_id','held_quantity'))
    qs=qs.annotate(quantity_difference=F('quantity')-F('ledger_now'),hold_difference=F('reserved')-F('production_held')-F('packing_held'),available=F('quantity')-F('reserved'))
    if filters['variance_only']:qs=qs.filter(~Q(quantity_difference=0)|~Q(hold_difference=0))
    return qs.order_by('item__code','location__code','lot','id')

def ledger(tenant,filters):
    if filters['variance_only']:raise ValidationError({'variance_only':'Variance filtering belongs to the stock reconciliation report.'})
    start,end=bounds(filters)
    qs=Movement.objects.filter(manufacturer=tenant,created_at__gte=start,created_at__lt=end).select_related('balance__item','balance__location','actor','document')
    search=filters['search'];qs=positions(qs,{**filters,'search':''},'balance__')
    if search:qs=qs.filter(Q(balance__item__code__icontains=search)|Q(balance__item__name__icontains=search)|Q(reference_label__icontains=search)|Q(document__reference__icontains=search)|Q(balance__lot__icontains=search)|Q(source_key__icontains=search))
    return qs.order_by('-created_at','-id')

def wip(tenant,filters):
    if filters.get('location') or filters.get('balance') or filters.get('lot') or filters['variance_only']:
        raise ValidationError('WIP groups complete material allocations, not individual warehouse positions. Clear location, balance, lot and variance filters.')
    qs=Material.objects.filter(manufacturer=tenant,job__planned_start__gte=filters['start'],job__planned_start__lte=filters['end']).select_related('job','item')
    if filters.get('item'):qs=qs.filter(item_id=filters['item'])
    if filters['search']:qs=qs.filter(Q(job__reference__icontains=filters['search'])|Q(item__code__icontains=filters['search'])|Q(item__name__icontains=filters['search']))
    entries=MaterialEntry.objects.filter(manufacturer=tenant,material_id=OuterRef('pk'))
    qs=qs.annotate(**{name:total(entries.filter(kind=name),'material_id','quantity') for name in ['issue','return','consume','scrap']},
        warehouse_reserved=total(Reservation.objects.filter(manufacturer=tenant,material_id=OuterRef('pk')),'material_id','remaining'))
    return qs.annotate(wip_quantity=F('issue')-F('return')-F('consume')-F('scrap')).order_by('job__reference','position','id')

def shipping(tenant,filters):
    if filters['variance_only']:raise ValidationError({'variance_only':'Use stock reconciliation to check ledger/reservation differences.'})
    start,end=bounds(filters)
    qs=PackLine.objects.filter(manufacturer=tenant,pack__status='dispatched',pack__shipment__dispatched_at__gte=start,pack__shipment__dispatched_at__lt=end).select_related('pack__shipment','pack__order','balance__item','balance__location','output__job')
    term=filters['search'];qs=positions(qs,{**filters,'search':''},'balance__')
    if term:qs=qs.filter(Q(pack__shipment__reference__icontains=term)|Q(pack__reference__icontains=term)|Q(pack__order__reference__icontains=term)|Q(balance__item__code__icontains=term)|Q(balance__lot__icontains=term))
    deliveries=DeliveryLine.objects.filter(manufacturer=tenant,pack_line_id=OuterRef('pk'))
    returns=ReturnReceipt.objects.filter(manufacturer=tenant,delivery_line__pack_line_id=OuterRef('pk'))
    qs=qs.annotate(**{name:total(deliveries,'pack_line_id',name+'_quantity') for name in ['accepted','damaged','refused']},
        returned_good=total(returns,'delivery_line__pack_line_id','accepted_quantity'),returned_scrap=total(returns,'delivery_line__pack_line_id','scrap_quantity'),
        lost=total(TransitLoss.objects.filter(manufacturer=tenant,pack_line_id=OuterRef('pk')),'pack_line_id','quantity'))
    return qs.annotate(in_transit=F('quantity')-F('accepted')-F('damaged')-F('refused')-F('lost'),unresolved_returns=F('damaged')+F('refused')-F('returned_good')-F('returned_scrap')).order_by('pack__shipment__reference','pack__reference','id')

def base(balance):return {'item_code':balance.item.code,'item_name':balance.item.name,'unit':balance.item.unit,'location':balance.location.code,'lot':balance.lot}


def reorder(tenant,filters):
    balances=Balance.objects.filter(manufacturer=tenant,item_id=OuterRef('pk'))
    qs=Item.objects.filter(manufacturer=tenant,active=True,reorder_level__gt=0).exclude(item_type='service')
    if filters.get('item'):qs=qs.filter(pk=filters['item'])
    if filters['search']:qs=qs.filter(Q(code__icontains=filters['search'])|Q(name__icontains=filters['search']))
    qs=qs.annotate(quantity=total(balances,'item_id','quantity'),reserved=total(balances,'item_id','reserved'))
    return qs.annotate(available=F('quantity')-F('reserved')).filter(available__lt=F('reorder_level')).annotate(
        threshold_gap=F('reorder_level')-F('available')).order_by('code','id')


def reorder_row(o):return {'id':o.pk,'item_code':o.code,'item_name':o.name,'unit':o.unit,
    'supply_route':o.supply_route,'reorder_level':o.reorder_level,'lead_time_days':o.lead_time_days,
    **{key:getattr(o,key) for key in ['quantity','reserved','available','threshold_gap']}}
def stock_row(o):return {'id':o.pk,**base(o),**{k:getattr(o,k) for k in ['opening','incoming','closing','quantity','reserved','available','production_held','packing_held','quantity_difference','hold_difference']},'outgoing':-o.outgoing}
def ledger_row(o):return {'id':o.pk,**base(o.balance),'posted_at':o.created_at,'quantity':o.quantity,'balance_after':o.balance_after,'source_kind':o.source_kind,'source_key':o.source_key,'reference':o.reference_label or (o.document.reference if o.document_id else o.source_key),'actor':o.actor.username,'balance_id':o.balance_id,'document_id':o.document_id}
def wip_row(o):return {'id':o.pk,'job_id':o.job_id,'job':o.job.reference,'job_status':o.job.status,'planned_start':o.job.planned_start,'item_code':o.item.code,'item_name':o.item.name,'unit':o.item.unit,'planned_quantity':o.planned_quantity,**{k:getattr(o,k) for k in ['issue','consume','scrap','warehouse_reserved','wip_quantity']},'returned':getattr(o,'return')}
def shipping_row(o):return {'id':o.pk,**base(o.balance),'shipment_id':o.pack.shipment_id,'shipment':o.pack.shipment.reference,'shipment_status':o.pack.shipment.status,'order':o.pack.order.reference,'package':o.pack.reference,'production_job':o.output.job.reference if o.output_id else 'Purchased stock','dispatched_at':o.pack.shipment.dispatched_at,'dispatched_quantity':o.quantity,**{k:getattr(o,k) for k in ['accepted','damaged','refused','returned_good','returned_scrap','lost','in_transit','unresolved_returns']}}

REPORTS={
    'reorder':(reorder,reorder_row,'Current low-stock review','Active stock items with a positive reorder level and current available quantity below it, across all locations and lots. Includes items with no stock positions. Threshold gap is not a purchase recommendation: open orders, inbound stock, demand timing and make/buy planning are not netted. No historical date or location filter applies.'),
    'stock':(stock,stock_row,'Stock movement & reconciliation','Posting dates select the historical movement period. Current quantity, holds and reconciliation are live values; historical reservation amounts are not inferred.'),
    'ledger':(ledger,ledger_row,'Posted stock traceability','Only immutable posted stock movements within the selected posting dates. Quantities retain their own item units.'),
    'wip':(wip,wip_row,'Current material WIP','Dates select job planned-start dates. Quantities and reservations are current cumulative facts for those jobs, not historical WIP snapshots.'),
    'shipping':(shipping,shipping_row,'Dispatch & delivery reconciliation','Dates select actual dispatch dates. Delivery, return, loss and outstanding quantities are current reconciliation of those dispatched lines.')}
