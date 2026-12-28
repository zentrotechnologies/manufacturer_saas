from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder,OrderEvent
from ManufacturingEngineering.models import Package
from ManufacturingEngineering.services import item_snapshot
from ManufacturingSupply import services as stock
from .models import Pack,PackLine,NumberSequence,Event

ZERO=Decimal('0')


def committed(query,excluding=None,for_output=False):
    query=query.exclude(pack__status__in=['cancelled','rejected'])
    if excluding:query=query.exclude(pack_id=excluding)
    totals=query.aggregate(q=Sum('quantity'),reopened=Sum('output_reusable_quantity' if for_output else 'order_reopened_quantity'))
    return (totals['q'] or ZERO)-(totals['reopened'] or ZERO)


def snapshot(pack):
    result={name:getattr(pack,name) for name in ['id','reference','status','version','order_id','package_type','marks','seal_number','handling_instructions','notes']}
    result.update({name:str(getattr(pack,name)) for name in ['net_weight','gross_weight','length_cm','width_cm','height_cm']})
    result['packed_at']=pack.packed_at.isoformat() if pack.packed_at else None
    result['order_snapshot']=pack.order_snapshot
    result['shipment_id']=pack.shipment_id
    result['lines']=[{'id':line.pk,'order_line':line.order_line_id,'output':line.output_id,'balance':line.balance_id,
        'item_snapshot':line.item_snapshot,'quantity':str(line.quantity),'held_quantity':str(line.held_quantity)} for line in pack.lines.all()]
    return result


def changed(pack,user,action,reason=''):
    pack.version+=1;pack.save()
    Event.objects.create(manufacturer=pack.manufacturer,pack=pack,actor=user,action=action,reason=reason,snapshot=snapshot(pack))


def validate(pack,values):
    if pack.order.kind!='sales_order' or pack.order.status!='confirmed':raise ValidationError({'order':'Select a confirmed sales order.'})
    if not values or len(values)>100:raise ValidationError({'lines':'Enter 1 to 100 package contents lines.'})
    by_order=defaultdict(lambda:ZERO);by_output=defaultdict(lambda:ZERO);by_balance=defaultdict(lambda:ZERO)
    seen=set()
    for row in values:
        order_line,report,balance,quantity=row['order_line'],row['output'],row['balance'],row['quantity']
        if any(obj.manufacturer_id!=pack.manufacturer_id for obj in [order_line,balance]+([report] if report else [])):raise ValidationError({'lines':'All contents must belong to this manufacturer.'})
        if order_line.document_id!=pack.order_id:raise ValidationError({'order_line':'Contents must belong to the selected order.'})
        if order_line.fulfilment_route=='service':raise ValidationError({'order_line':'Record service acceptance instead of packing service stock.'})
        if order_line.fulfilment_route=='purchased':
            if report or not order_line.item_id or balance.item_id!=order_line.item_id:
                raise ValidationError({'balance':'Purchased lines require matching master stock and no production output.'})
            if balance.item.item_type=='service' or balance.item.supply_route not in ['buy','mixed']:
                raise ValidationError({'balance':'Choose purchased physical stock.'})
            if order_line.unit!=balance.item.unit:raise ValidationError({'order_line':'Order and stock units must match.'})
        else:
            if not report or report.status!='posted' or report.accepted_quantity<=0:raise ValidationError({'output':'Only posted quality-accepted production output can be packed.'})
            job=report.job
            if job.parent_material_id or job.order_line_id not in [None,order_line.pk]:raise ValidationError({'output':'Choose root production output for this order line, or standard finished-stock output.'})
            if not Package.objects.filter(manufacturer=pack.manufacturer,order_line=order_line,output_item_id=job.output_item_id,status='released').exists():
                raise ValidationError({'output':'The output item must match the released engineering BOM for this order line.'})
            if order_line.unit!=job.output_item.unit:raise ValidationError({'order_line':'Order and output units must match.'})
            if balance.item_id!=job.output_item_id or balance.lot!=report.lot:raise ValidationError({'balance':'Stock item and lot/serial must match the accepted output report.'})
        if not balance.item.active or not balance.location.active:raise ValidationError({'balance':'Use active stock items and locations.'})
        stock.stock_key(balance.item,balance.lot,quantity)
        identity=(order_line.pk,report.pk if report else None,balance.pk)
        if identity in seen:raise ValidationError({'lines':'Combine repeated order/output/stock lines into one quantity.'})
        seen.add(identity);by_order[order_line]+=quantity;by_balance[balance]+=quantity
        if report:by_output[report]+=quantity
    for line,quantity in by_order.items():
        remaining=line.quantity-committed(line.packed_lines.all(),pack.pk)
        if quantity>remaining:raise ValidationError({'quantity':f'Order line {line.position}: only {remaining} remains available for packing plans.'})
    for report,quantity in by_output.items():
        remaining=report.accepted_quantity-committed(report.packed_lines.all(),pack.pk,for_output=True)
        if quantity>remaining:raise ValidationError({'quantity':f'Output report {report.pk}: only {remaining} accepted units remain unassigned.'})
    for balance,quantity in by_balance.items():
        own=pack.lines.filter(balance=balance).aggregate(q=Sum('held_quantity'))['q'] or ZERO if pack.pk else ZERO
        if quantity>balance.quantity-balance.reserved+own:raise ValidationError({'balance':f'{balance.item.code} at {balance.location.code}: insufficient unreserved stock.'})


def save_lines(pack,values):
    pack.lines.all().delete()
    for row in values:PackLine.objects.create(manufacturer=pack.manufacturer,pack=pack,item_snapshot=item_snapshot(row['balance'].item),**row)


@transaction.atomic
def create(tenant,user,values,key,digest):
    stock.lock_tenant(tenant)
    rows=values.pop('lines');order=values['order']
    pack=Pack(manufacturer=tenant,created_by=user,client_request_id=key,request_hash=digest,**values)
    validate(pack,rows)
    sequence,_=NumberSequence.objects.select_for_update().get_or_create(manufacturer=tenant)
    sequence.last_number+=1;sequence.save();pack.reference=f'PACK/{timezone.localdate().year}/{sequence.last_number:05d}'
    pack.order_snapshot={name:getattr(order,name) for name in ['reference','customer_name','contact_person','customer_email','customer_phone','shipping_address','delivery_terms','customer_po']}
    pack.save();save_lines(pack,rows);changed(pack,user,'created');return pack


def edit(pack,user,values):
    if pack.status!='draft':raise ValidationError({'status':'Only draft packing records can be edited.'})
    if 'order' in values and values['order']!=pack.order:raise ValidationError({'order':'Order identity is permanent. Cancel the unused plan and create a replacement.'})
    rows=values.pop('lines',None)
    for name,value in values.items():setattr(pack,name,value)
    rows=rows if rows is not None else [{'order_line':l.order_line,'output':l.output,'balance':l.balance,'quantity':l.quantity} for l in pack.lines.select_related('order_line','output__job__output_item','balance__item','balance__location')]
    validate(pack,rows);pack.save();save_lines(pack,rows);changed(pack,user,'updated');return pack


def tracker(pack,user):
    if not pack.order.tracking_order_id:return
    order=WorkOrder.objects.select_for_update().get(manufacturer=pack.manufacturer,pk=pack.order.tracking_order_id)
    candidates=[i for i,name in enumerate(order.stages) if any(word in name.lower() for word in ['packag','packing'])]
    if not candidates or candidates[0]<=order.stage_index:return
    previous=order.stages[order.stage_index];order.stage_index=candidates[0];order.revision+=1;order.save()
    OrderEvent.objects.create(order=order,actor=user,previous_stage=previous,stage=order.stages[order.stage_index])


def action(pack,user,action,reason,checks):
    if pack.shipment_id:raise ValidationError({'shipment':'Remove this package from its draft shipment before changing its packing state.'})
    allowed={'submit':['draft'],'approve_pack':['submitted'],'reject':['submitted'],'withdraw':['submitted'],'reopen':['rejected'],'unpack':['packed'],'cancel':['draft','submitted','rejected']}
    if pack.status not in allowed.get(action,[]):raise ValidationError({'action':'This action is unavailable in the current packing state.'})
    if len(reason.strip())<10:raise ValidationError({'reason':'Give a meaningful reason of at least 10 characters.'})
    if action in ['submit','approve_pack','reopen']:
        rows=[{'order_line':l.order_line,'output':l.output,'balance':l.balance,'quantity':l.quantity} for l in pack.lines.select_related('order_line','output__job__output_item','balance__item','balance__location')]
        validate(pack,rows)
    if action=='approve_pack':
        if not all(checks.get(name) is True for name in ['contents_checked','protection_checked','labels_checked','measurements_checked']):
            raise ValidationError({'checks':'Confirm contents, protection, labels and measurements before sealing this package.'})
        with stock.posting_scope():
            for line in pack.lines.select_related('balance'):
                balance=type(line.balance).objects.select_for_update().get(pk=line.balance_id,manufacturer=pack.manufacturer)
                if balance.quantity-balance.reserved<line.quantity:raise ValidationError({'balance':'Stock changed. Refresh before packing.'})
                balance.reserved+=line.quantity;balance.version+=1;balance.save()
                line.held_quantity=line.quantity;line.save(update_fields=['held_quantity'])
        pack.packed_at=timezone.now();pack.status='packed';tracker(pack,user)
    elif action=='unpack':
        with stock.posting_scope():
            for line in pack.lines.select_related('balance'):
                balance=type(line.balance).objects.select_for_update().get(pk=line.balance_id,manufacturer=pack.manufacturer)
                if balance.reserved<line.held_quantity:raise ValidationError({'balance':'Packing reservation does not reconcile. Contact the administrator.'})
                balance.reserved-=line.held_quantity;balance.version+=1;balance.save()
                line.held_quantity=ZERO;line.save(update_fields=['held_quantity'])
        pack.status='draft';pack.packed_at=None
    else:pack.status={'submit':'submitted','reject':'rejected','withdraw':'draft','reopen':'draft','cancel':'cancelled'}[action]
    check_labels={'contents_checked':'contents and quantities','protection_checked':'protection and handling','labels_checked':'marks and labels','measurements_checked':'weights and dimensions'}
    confirmed=[check_labels[name] for name,value in checks.items() if value]
    changed(pack,user,action,reason+(' | Verified: '+', '.join(confirmed) if confirmed else ''))
    return pack
