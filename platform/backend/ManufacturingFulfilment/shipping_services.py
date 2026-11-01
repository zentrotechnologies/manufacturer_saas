from datetime import timedelta
from decimal import Decimal
from django.db.models import Sum,F
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder,OrderEvent
from ManufacturingSupply.models import Balance
from ManufacturingSupply import services as stock
from . import services as packing
from .models import (Shipment,Pack,PackLine,NumberSequence,ShipmentEvent,TransitEvent,
    DeliveryReceipt,DeliveryLine,ReturnReceipt,TransitLoss)

ZERO=Decimal('0')


def total(query,field):return query.aggregate(value=Sum(field))['value'] or ZERO


def line_state(line):
    deliveries=line.deliveries.aggregate(accepted=Sum('accepted_quantity'),damaged=Sum('damaged_quantity'),refused=Sum('refused_quantity'))
    accepted=deliveries['accepted'] or ZERO;damaged=deliveries['damaged'] or ZERO;refused=deliveries['refused'] or ZERO
    returns=ReturnReceipt.objects.filter(manufacturer=line.manufacturer,delivery_line__pack_line=line)
    good=total(returns,'accepted_quantity');scrap=total(returns,'scrap_quantity');lost=total(line.losses.all(),'quantity')
    return {'accepted':accepted,'damaged':damaged,'refused':refused,'returned_good':good,'returned_scrap':scrap,'lost':lost,
        'outstanding':line.quantity-accepted-damaged-refused-lost if line.pack.status=='dispatched' else ZERO,'return_pending':damaged+refused-good-scrap}


def lines(shipment):return PackLine.objects.filter(manufacturer=shipment.manufacturer,pack__shipment=shipment).select_related('pack','balance__item','balance__location','order_line','output__job')


def snapshot(shipment):
    fields=['id','reference','status','version','order_id','transport_mode','carrier_name','vehicle_number','driver_name','driver_phone',
        'tracking_reference','document_reference','delivery_contact','delivery_phone','destination_address','instructions','notes','order_snapshot']
    result={field:getattr(shipment,field) for field in fields}
    result.update({field:getattr(shipment,field).isoformat() if getattr(shipment,field) else None for field in ['planned_dispatch','expected_delivery','dispatched_at','delivered_at']})
    result['packages']=list(shipment.packages.values_list('id',flat=True))
    result['lines']=[{'id':line.pk,'pack_id':line.pack_id,'quantity':str(line.quantity),**{key:str(value) for key,value in line_state(line).items()}} for line in lines(shipment)]
    return result


def changed(shipment,user,action,reason=''):
    shipment.version+=1;shipment.save()
    ShipmentEvent.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,actor=user,action=action,reason=reason,snapshot=snapshot(shipment))


def validate_packages(shipment,packages):
    if shipment.order.kind!='sales_order' or shipment.order.status!='confirmed':raise ValidationError({'order':'Choose a confirmed sales order.'})
    if shipment.destination_address.strip()!=shipment.order.shipping_address.strip() and len(shipment.notes.strip())<20:
        raise ValidationError({'notes':'Explain the delivery address difference from the confirmed order in at least 20 characters.'})
    if not packages or len(packages)>100:raise ValidationError({'packages':'Choose 1 to 100 packed packages.'})
    if len({p.pk for p in packages})!=len(packages):raise ValidationError({'packages':'Each package can appear only once.'})
    if sum(pack.lines.count() for pack in packages)>500:raise ValidationError({'packages':'Use at most 500 contents lines per shipment; split large loads into separate shipments.'})
    for pack in packages:
        if pack.manufacturer_id!=shipment.manufacturer_id or pack.order_id!=shipment.order_id:raise ValidationError({'packages':'Every package must belong to this manufacturer and customer order.'})
        if pack.status!='packed' or pack.shipment_id not in [None,shipment.pk]:raise ValidationError({'packages':f'{pack.reference} is not available packed stock or already belongs to another shipment.'})
        if not pack.lines.exists() or pack.lines.exclude(held_quantity=F('quantity')).exists():raise ValidationError({'packages':f'{pack.reference}: stock holds do not reconcile.'})


def assign_packages(shipment,packages,user):
    selected={pack.pk for pack in packages}
    for pack in shipment.packages.exclude(pk__in=selected):
        pack.shipment=None;packing.changed(pack,user,'shipment_removed',shipment.reference)
    for pack in packages:
        if pack.shipment_id!=shipment.pk:
            pack.shipment=shipment;packing.changed(pack,user,'shipment_assigned',shipment.reference)


def create(tenant,user,values,key,digest):
    packages=values.pop('packages');shipment=Shipment(manufacturer=tenant,created_by=user,client_request_id=key,request_hash=digest,**values)
    validate_packages(shipment,packages)
    sequence,_=NumberSequence.objects.select_for_update().get_or_create(manufacturer=tenant);sequence.last_number+=1;sequence.save()
    shipment.reference=f'SHIP/{timezone.localdate().year}/{sequence.last_number:05d}'
    shipment.order_snapshot={field:getattr(shipment.order,field) for field in ['reference','customer_name','customer_po','shipping_address','contact_person','customer_phone','delivery_terms']}
    shipment.save();assign_packages(shipment,packages,user);changed(shipment,user,'created');return shipment


def edit(shipment,user,values):
    if shipment.status!='draft':raise ValidationError({'status':'Only draft shipments can be edited.'})
    if values.get('order',shipment.order)!=shipment.order:raise ValidationError({'order':'Customer order identity is permanent.'})
    packages=values.pop('packages',list(shipment.packages.all()))
    for name,value in values.items():setattr(shipment,name,value)
    validate_packages(shipment,packages);shipment.save();assign_packages(shipment,packages,user);changed(shipment,user,'updated');return shipment


def tracker(shipment,user,delivery=False):
    if not shipment.order.tracking_order_id:return
    if delivery:
        for order_line in shipment.order.items.all():
            received=total(DeliveryLine.objects.filter(manufacturer=shipment.manufacturer,pack_line__order_line=order_line),'accepted_quantity')
            if received<order_line.quantity:return
    order=WorkOrder.objects.select_for_update().get(manufacturer=shipment.manufacturer,pk=shipment.order.tracking_order_id)
    tokens=['delivery','delivered'] if delivery else ['logistic','dispatch','shipping']
    candidates=[i for i,name in enumerate(order.stages) if any(token in name.lower() for token in tokens)]
    if not candidates or candidates[0]<=order.stage_index:return
    previous=order.stages[order.stage_index];order.stage_index=candidates[0];order.revision+=1;order.save()
    OrderEvent.objects.create(order=order,actor=user,previous_stage=previous,stage=order.stages[order.stage_index])


def dispatch(shipment,user,reason,checks):
    if not all(checks.get(name) is True for name in ['packages_checked','documents_checked','transport_checked']):raise ValidationError({'checks':'Confirm packages/seals, transport documents and carrier/vehicle handover.'})
    if not shipment.document_reference.strip() or not shipment.tracking_reference.strip():raise ValidationError({'documents':'Record transport/delivery document and carrier/collection references before dispatch.'})
    if shipment.transport_mode=='road' and (not shipment.vehicle_number.strip() or not shipment.driver_name.strip()):raise ValidationError({'vehicle':'Road dispatch requires vehicle number and driver name.'})
    packages=list(shipment.packages.select_for_update());validate_packages(shipment,packages)
    with stock.posting_scope():
        for line in lines(shipment):
            balance=Balance.objects.select_for_update().get(pk=line.balance_id,manufacturer=shipment.manufacturer)
            if line.held_quantity!=line.quantity or balance.reserved<line.quantity:raise ValidationError({'stock':'Packed stock holds do not reconcile. Refresh and investigate before dispatch.'})
            balance.reserved-=line.quantity;balance.version+=1;balance.save()
            line.held_quantity=ZERO;line.save(update_fields=['held_quantity'])
            stock.move_stock(shipment.manufacturer,user,balance.item,balance.location,balance.lot,-line.quantity,'dispatch',f'dispatch:{shipment.pk}:line:{line.pk}',reason,reference_label=shipment.reference)
        for pack in packages:
            pack.status='dispatched';packing.changed(pack,user,'dispatched',shipment.reference+' · '+reason)
    shipment.dispatched_at=timezone.now();shipment.status='dispatched';tracker(shipment,user)


def action(shipment,user,action,reason,checks):
    allowed={'submit':['draft'],'approve':['submitted'],'reject':['submitted'],'withdraw':['submitted','approved'],'reopen':['rejected'],
        'cancel':['draft','submitted','approved','rejected'],'dispatch':['approved'],'close':['delivered','exception']}
    if shipment.status not in allowed.get(action,[]):raise ValidationError({'action':'This action is unavailable in the current shipment state.'})
    if action in ['submit','approve','reopen']:validate_packages(shipment,list(shipment.packages.all()))
    if action=='dispatch':dispatch(shipment,user,reason,checks)
    elif action=='cancel':
        shipment.status='cancelled';shipment.save();assign_packages(shipment,[],user)
    elif action=='close':
        if any(values['outstanding'] or values['return_pending'] for values in [line_state(line) for line in lines(shipment)]):raise ValidationError({'status':'Resolve every undelivered quantity and receive/inspect refused or damaged returns before closure.'})
        shipment.status='closed'
    else:shipment.status={'submit':'submitted','approve':'approved','reject':'rejected','withdraw':'draft','reopen':'draft'}[action]
    changed(shipment,user,action,reason);return shipment


def active(shipment):
    if shipment.status not in ['dispatched','in_transit','exception']:raise ValidationError({'status':'This shipment is not open for transit, delivery or exception recording.'})


def occurrence(shipment,value,earliest=None):
    if value<(earliest or shipment.dispatched_at) or value>timezone.now()+timedelta(minutes=5):raise ValidationError({'occurred_at':'Use an actual time after dispatch/source occurrence and no more than five minutes into the future.'})


def refresh_delivery(shipment,user):
    states=[line_state(line) for line in lines(shipment)]
    if states and all(not state['outstanding'] and not state['return_pending'] and not state['lost'] and not state['returned_good'] and not state['returned_scrap'] for state in states):
        shipment.status='delivered';shipment.delivered_at=timezone.now();tracker(shipment,user,delivery=True)
    elif any(state['damaged'] or state['refused'] or state['lost'] for state in states):shipment.status='exception'
    else:shipment.status='in_transit'


def transit(shipment,user,values,key,digest):
    active(shipment);occurrence(shipment,values['occurred_at'])
    latest=shipment.transit_events.order_by('-occurred_at').first()
    if latest and values['occurred_at']<latest.occurred_at:raise ValidationError({'occurred_at':'Transit updates must follow the most recent recorded transit time.'})
    entry=TransitEvent.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,actor=user,client_request_id=key,request_hash=digest,**values)
    if entry.kind in ['delayed','failed_attempt']:shipment.status='exception'
    elif not any(line_state(line)['return_pending'] or line_state(line)['lost'] for line in lines(shipment)):shipment.status='in_transit'
    changed(shipment,user,'transit_'+entry.kind,entry.location+' · '+entry.notes);return entry


def proof(shipment,attachment,kinds):
    if not attachment.file or not attachment.file.storage.exists(attachment.file.name):raise ValidationError({'proof':'The evidence file is unavailable. Upload a readable file before recording this action.'})
    if attachment.shipment_id!=shipment.pk or attachment.manufacturer_id!=shipment.manufacturer_id or attachment.kind not in kinds:raise ValidationError({'proof':'Choose the correct evidence type attached to this shipment.'})


def delivery(shipment,user,values,key,digest):
    active(shipment);occurrence(shipment,values['occurred_at']);proof(shipment,values['proof'],['delivery_evidence'])
    rows=values.pop('lines');seen=set()
    for row in rows:
        line=row['pack_line'];quantity=row['accepted_quantity']+row['damaged_quantity']+row['refused_quantity']
        if line.manufacturer_id!=shipment.manufacturer_id or line.pack.shipment_id!=shipment.pk or line.pk in seen:raise ValidationError({'lines':'Choose distinct contents lines from this shipment.'})
        if quantity<=0 or quantity>line_state(line)['outstanding']:raise ValidationError({'quantity':'Dispositions must be positive in total and cannot exceed the quantity still in transit.'})
        for field in ['accepted_quantity','damaged_quantity','refused_quantity']:
            if row[field]:stock.stock_key(line.balance.item,line.balance.lot,row[field])
        if (row['damaged_quantity'] or row['refused_quantity']) and len(row.get('notes','').strip())<10:raise ValidationError({'notes':'Describe damage or refusal for each affected line.'})
        seen.add(line.pk)
    receipt=DeliveryReceipt.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,actor=user,client_request_id=key,request_hash=digest,**values)
    for row in rows:DeliveryLine.objects.create(manufacturer=shipment.manufacturer,receipt=receipt,**row)
    refresh_delivery(shipment,user);changed(shipment,user,'delivery_recorded',receipt.receipt_reference+' · '+receipt.notes);return receipt


def receive_return(shipment,user,values,key,digest):
    active(shipment);source=values['delivery_line'];line=source.pack_line
    if source.manufacturer_id!=shipment.manufacturer_id or source.receipt.shipment_id!=shipment.pk:raise ValidationError({'delivery_line':'Choose a damaged/refused delivery line from this shipment.'})
    occurrence(shipment,values['received_at'],source.receipt.occurred_at);proof(shipment,values['proof'],['return_inspection'])
    quantity=values['accepted_quantity']+values['scrap_quantity']
    previous=total(source.returns.all(),'accepted_quantity')+total(source.returns.all(),'scrap_quantity')
    if quantity<=0 or quantity>source.damaged_quantity+source.refused_quantity-previous:raise ValidationError({'quantity':'Return dispositions cannot exceed this delivery line’s unreceived damaged/refused quantity.'})
    for name in ['accepted_quantity','scrap_quantity']:
        if values[name]:stock.stock_key(line.balance.item,line.balance.lot,values[name])
    if values['accepted_quantity'] and not values.get('location'):raise ValidationError({'location':'Choose the inspected returned goods stock location.'})
    result=ReturnReceipt.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,actor=user,client_request_id=key,request_hash=digest,**values)
    with stock.posting_scope():
        if result.accepted_quantity:stock.move_stock(shipment.manufacturer,user,line.balance.item,result.location,line.balance.lot,result.accepted_quantity,'customer_return',f'shipment-return:{shipment.pk}:{result.pk}',result.inspection_notes,reference_label=shipment.reference)
        line.order_reopened_quantity+=quantity;line.output_reusable_quantity+=result.accepted_quantity
        line.save(update_fields=['order_reopened_quantity','output_reusable_quantity'])
    refresh_delivery(shipment,user);changed(shipment,user,'return_inspected',result.inspection_notes);return result


def loss(shipment,user,values,key,digest):
    active(shipment);line=values['pack_line'];proof(shipment,values['proof'],['carrier_claim'])
    if line.manufacturer_id!=shipment.manufacturer_id or line.pack.shipment_id!=shipment.pk:raise ValidationError({'pack_line':'Choose this shipment’s contents line.'})
    if values['quantity']>line_state(line)['outstanding']:raise ValidationError({'quantity':'Loss cannot exceed the quantity still in transit.'})
    stock.stock_key(line.balance.item,line.balance.lot,values['quantity'])
    entry=TransitLoss.objects.create(manufacturer=shipment.manufacturer,shipment=shipment,actor=user,client_request_id=key,request_hash=digest,**values)
    with stock.posting_scope():line.order_reopened_quantity+=entry.quantity;line.save(update_fields=['order_reopened_quantity'])
    refresh_delivery(shipment,user);changed(shipment,user,'transit_loss',entry.claim_reference+' · '+entry.reason);return entry
