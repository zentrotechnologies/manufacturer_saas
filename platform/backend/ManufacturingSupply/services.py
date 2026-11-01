from collections import defaultdict
from decimal import Decimal,ROUND_HALF_UP
from contextlib import contextmanager
from django.db import connection,transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from core.models import Membership,WorkOrder,OrderEvent
from ManufacturingEngineering.models import Package
from ManufacturingEngineering import services as engineering
from ManufacturingMasters.models import Item
from .models import Document,Line,Location,Balance,Movement,Event,NumberSequence

ZERO=Decimal('0')
LIMIT=Decimal('100000000000000')


def lock_tenant(tenant):
    sequence,_=NumberSequence.objects.select_for_update().get_or_create(manufacturer=tenant)
    return sequence


def number(tenant,kind):
    sequence=lock_tenant(tenant);sequence.last_number+=1;sequence.save()
    prefix={'request':'PR','purchase':'PO','receipt':'GRN','return':'VR','adjustment':'ADJ','transfer':'TRF'}[kind]
    return f'{prefix}/{timezone.localdate().year}/{sequence.last_number:05d}'


def money(value): return value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)


def vendor_snapshot(vendor):
    if not vendor:return {}
    return {name:getattr(vendor,name) for name in ['id','code','name','legal_name','contact_person','email','phone','gstin','billing_address','shipping_address','payment_terms']}


def snapshot(document):
    return {'id':document.pk,'kind':document.kind,'reference':document.reference,'status':document.status,'version':document.version,
        'source_id':document.source_id,'package_id':document.package_id,'vendor':document.vendor_snapshot,
        'document_date':str(document.document_date),'expected_date':str(document.expected_date) if document.expected_date else None,
        'external_reference':document.external_reference,'invoice_reference':document.invoice_reference,
        'payment_terms':document.payment_terms,'delivery_terms':document.delivery_terms,'currency':document.currency,
        'from_location_id':document.from_location_id,'to_location_id':document.to_location_id,
        'adjustment_direction':document.adjustment_direction,'notes':document.notes,'close_reason':document.close_reason,
        'subtotal':str(document.subtotal),'tax_amount':str(document.tax_amount),'total_amount':str(document.total_amount),
        'lines':[{'id':line.pk,'item':line.item_snapshot,'source_line_id':line.source_line_id,
            'required_quantity':str(line.required_quantity),'quantity':str(line.quantity),'accepted_quantity':str(line.accepted_quantity),
            'lot':line.lot,'return_bucket':line.return_bucket,'unit_price':str(line.unit_price),'tax_percent':str(line.tax_percent),
            'base_amount':str(line.base_amount),'tax_amount':str(line.tax_amount),'notes':line.notes} for line in document.lines.all()]}


def audit(document,user,action,reason=''):
    Event.objects.create(manufacturer=document.manufacturer,document=document,actor=user,action=action,reason=reason,snapshot=snapshot(document))


def sync_tracker(document,user,receiving=False):
    root=document
    for _ in range(3):
        if root.package_id:break
        if not root.source_id:return
        root=root.source
    if not root.package_id or not root.package.order_line_id:return
    sale=root.package.order_line.document
    if not sale.tracking_order_id:return
    ids=set(sale.items.values_list('id',flat=True))
    released=set(Package.objects.filter(manufacturer=document.manufacturer,order_line_id__in=ids,status='released').values_list('order_line_id',flat=True))
    if ids-released:return
    tracker=WorkOrder.objects.select_for_update().get(manufacturer=document.manufacturer,pk=sale.tracking_order_id)
    tokens=['goods receipt','raw inventory','material receipt'] if receiving else ['procurement','make planning']
    candidates=[i for i,stage in enumerate(tracker.stages) if any(token in stage.lower() for token in tokens)]
    if not candidates or candidates[0]<=tracker.stage_index:return
    previous=tracker.stages[tracker.stage_index];tracker.stage_index=candidates[0];tracker.revision+=1;tracker.save()
    OrderEvent.objects.create(order=tracker,actor=user,previous_stage=previous,stage=tracker.stages[tracker.stage_index])


def returned(receipt_line,bucket):
    return sum(receipt_line.children.filter(document__kind='return',document__status='posted',return_bucket=bucket).values_list('quantity',flat=True),ZERO)


def accepted(purchase_line):
    total=ZERO
    for line in purchase_line.children.filter(document__kind='receipt',document__status='posted'):
        total+=line.accepted_quantity-returned(line,'accepted')
    return total


def remaining(request_line,excluding=None):
    used=ZERO
    qs=request_line.children.filter(document__kind='purchase').exclude(document__status__in=['cancelled','rejected'])
    if excluding:qs=qs.exclude(document_id=excluding)
    for line in qs.select_related('document'):
        used+=accepted(line) if line.document.status=='closed' else line.quantity
    return max(ZERO,request_line.quantity-used)


def bom_requirements(package):
    values=defaultdict(lambda:ZERO)
    for row in engineering.material_plan(package)['rows']:
        if row['supply_route']=='buy':values[row['item_id']]+=Decimal(row['required_quantity'])
    if any(quantity>=Decimal('100000000000') for quantity in values.values()):
        raise ValidationError({'package':'Aggregated BOM requirements exceed supported quantities.'})
    return dict(values)


def stock_key(item,lot,quantity):
    if item.item_type=='service':raise ValidationError({'item':'Services do not have physical stock.'})
    if item.tracking=='none' and lot:raise ValidationError({'lot':f'{item.code} is not lot/serial tracked. Leave lot blank.'})
    if item.tracking!='none' and not lot:raise ValidationError({'lot':f'Enter a lot/serial identifier for {item.code}.'})
    if item.tracking=='serial' and abs(quantity)!=1:raise ValidationError({'quantity':f'{item.code}: enter one line per serial number, quantity 1.'})
    if item.unit in ['NOS','SET'] and quantity%1:raise ValidationError({'quantity':f'{item.code}: NOS/SET quantities must be whole numbers.'})


@contextmanager
def posting_scope():
    previous=''
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('zentro.stock_posting',true)");previous=cursor.fetchone()[0] or ''
            cursor.execute("SELECT set_config('zentro.stock_posting','on',true)")
    try:yield
    finally:
        if connection.vendor=='postgresql' and not connection.needs_rollback:
            with connection.cursor() as cursor:cursor.execute("SELECT set_config('zentro.stock_posting',%s,true)",[previous])


def move_stock(tenant,user,item,location,lot,quantity,source_kind,source_key,reason,document=None,reference_label=''):
    """Requires a transaction; takes the tenant supply lock. Ledger and balance commit together."""
    if not connection.in_atomic_block:raise RuntimeError('Stock posting requires a transaction.')
    if not Membership.objects.filter(manufacturer=tenant,manufacturer__active=True,user=user,user__is_active=True,active=True,role='admin').exists():
        raise PermissionDenied('Active Manufacturer Admin required for stock posting.')
    lock_tenant(tenant)
    if document and document.manufacturer_id!=tenant.pk:raise ValidationError({'document':'Posting source belongs to another manufacturer.'})
    if item.manufacturer_id!=tenant.pk or location.manufacturer_id!=tenant.pk:raise ValidationError({'detail':'Stock references must belong to this manufacturer.'})
    item=Item.objects.select_for_update().get(pk=item.pk,manufacturer=tenant)
    location=Location.objects.select_for_update().get(pk=location.pk,manufacturer=tenant)
    if not item.active or not location.active:raise ValidationError({'detail':'Item and location must be active for stock posting.'})
    quantity=Decimal(quantity)
    if not quantity or quantity.as_tuple().exponent < -3:raise ValidationError({'quantity':'Use a nonzero quantity with at most 3 decimal places.'})
    stock_key(item,lot,quantity)
    existing=Movement.objects.filter(manufacturer=tenant,source_key=source_key).first()
    if existing:raise ValidationError({'detail':'This stock operation has already been posted.'})
    with posting_scope():
        balance,_=Balance.objects.select_for_update().get_or_create(manufacturer=tenant,item=item,location=location,lot=lot,defaults={'tracking':item.tracking})
        after=balance.quantity+quantity
        if after<balance.reserved:raise ValidationError({'quantity':f'{item.code} at {location.code}: insufficient unreserved stock. Available {balance.quantity-balance.reserved} {item.unit}.'})
        if after>=Decimal('10000000000000'):raise ValidationError({'quantity':'Stock balance exceeds supported limits.'})
        if item.tracking=='serial' and quantity>0 and Balance.objects.filter(manufacturer=tenant,item=item,lot=lot,quantity__gt=0).exists():
            raise ValidationError({'lot':f'Serial {lot} is already in stock.'})
        balance.quantity=after;balance.version+=1;balance.save()
        return Movement.objects.create(manufacturer=tenant,balance=balance,item_snapshot=engineering.item_snapshot(item),
            quantity=quantity,balance_after=after,source_kind=source_kind,source_key=source_key,reference_label=reference_label or (document.reference if document else ''),document=document,actor=user,reason=reason[:1000])


def check_identity(document):
    source=document.source;kind=document.kind
    mapping={'purchase':'request','receipt':'purchase','return':'receipt'}
    if source and (kind not in mapping or source.kind!=mapping[kind]):raise ValidationError({'source':'Choose the correct preceding document type.'})
    if kind in ['receipt','return'] and not source:raise ValidationError({'source':'Select the source purchase order or posted receipt.'})
    if document.package_id and kind!='request':raise ValidationError({'package':'Link engineering to the purchase request, then convert downstream documents.'})
    if kind=='request' and document.package_id and document.package.kind!='order':raise ValidationError({'package':'Purchase requests must use a released order engineering package.'})
    if source and source.manufacturer_id!=document.manufacturer_id:raise ValidationError({'source':'Source belongs to another manufacturer.'})
    if kind in ['receipt','return'] and source:
        if document.vendor_id and document.vendor_id!=source.vendor_id:raise ValidationError({'vendor':'Vendor must match the source.'})
        document.vendor=source.vendor;document.vendor_snapshot=source.vendor_snapshot;document.currency=source.currency
    if document.from_location_id and document.to_location_id and document.from_location_id==document.to_location_id and kind=='transfer':
        raise ValidationError({'to_location':'Choose a different destination location.'})


def validate_lines(document,lines):
    if len(lines)>1000:raise ValidationError({'lines':'Use at most 1000 lines per document.'})
    source=document.source;kind=document.kind;grouped=defaultdict(lambda:ZERO)
    serials=set()
    needs=bom_requirements(document.package) if document.package_id else {}
    for index,values in enumerate(lines,1):
        item=values['item'];parent=values.get('source_line');quantity=values['quantity']
        if not item.active:raise ValidationError({'lines':f'Component {index}: item is inactive.'})
        if kind in ['request','purchase'] and item.supply_route not in ['buy','mixed']:
            raise ValidationError({'lines':f'{item.code} uses Make; create its production job rather than a purchase.'})
        if source:
            if not parent or parent.document_id!=source.pk or parent.item_id!=item.pk:
                raise ValidationError({'lines':f'Line {index}: select a matching line from the chosen source document.'})
            grouped[(parent.pk,values.get('return_bucket','accepted') if kind=='return' else '')]+=quantity
        elif parent:raise ValidationError({'lines':'Source lines require a source document.'})
        if document.package_id:
            grouped[(item.pk,'requirement')]+=quantity
            if item.pk not in needs:raise ValidationError({'lines':f'{item.code} is not a Buy requirement in this released BOM.'})
        if kind in ['receipt','adjustment','transfer'] and item.item_type!='service':stock_key(item,values.get('lot',''),quantity)
        if kind in ['receipt','adjustment','transfer'] and item.tracking=='serial':
            key=(item.pk,values.get('lot',''))
            if key in serials:raise ValidationError({'lot':'The same serial number cannot appear more than once in a stock document.'})
            serials.add(key)
        if kind in ['adjustment','transfer'] and item.item_type=='service':raise ValidationError({'lines':'Services cannot be adjusted or transferred as stock.'})
        if kind=='receipt' and values['accepted_quantity']<quantity and not values.get('notes','').strip():
            raise ValidationError({'lines':'Record inspection/rejection notes for any rejected quantity.'})
        if kind=='receipt' and item.tracking=='serial' and values['accepted_quantity'] not in [0,1]:
            raise ValidationError({'accepted_quantity':'Accept or reject the whole serial-tracked unit.'})
        if kind=='return' and parent:
            if not values.get('notes','').strip():raise ValidationError({'lines':'Enter a reason for each return line.'})
            values['lot']=parent.lot
            if item.item_type=='service':raise ValidationError({'lines':'Service corrections require a credit/accounting workflow, not a physical vendor return.'})
            stock_key(item,parent.lot,quantity)
        if kind!='receipt' and values.get('accepted_quantity',0):raise ValidationError({'lines':'Accepted quantity is only entered on goods receipts.'})
        if item.tracking=='serial' and kind in ['request','purchase'] and quantity%1:
            raise ValidationError({'quantity':'Serial-tracked items must be ordered in whole units.'})
        if kind in ['request','purchase'] and item.item_type!='service' and item.unit in ['NOS','SET'] and quantity%1:
            raise ValidationError({'quantity':'NOS/SET items must be requested and ordered in whole units.'})
    for (identity,bucket),quantity in grouped.items():
        if bucket=='requirement':
            if quantity>needs[identity]:raise ValidationError({'lines':'Requested quantity exceeds the released BOM requirement. Reconcile stock/engineering changes before increasing demand.'})
            continue
        parent=next(row['source_line'] for row in lines if row.get('source_line') and row['source_line'].pk==identity)
        if kind=='purchase':limit=remaining(parent,excluding=document.pk)
        elif kind=='receipt':limit=max(ZERO,parent.quantity-accepted(parent))
        else:limit=(parent.accepted_quantity if bucket=='accepted' else parent.quantity-parent.accepted_quantity)-returned(parent,bucket)
        if quantity>limit:raise ValidationError({'lines':f'{parent.item_snapshot.get("code",parent.item.code)}: quantity {quantity} exceeds remaining {limit}.'})


def save_lines(document,lines):
    validate_lines(document,lines)
    old_ids=set(document.lines.values_list('id',flat=True))
    if old_ids and Line.objects.filter(source_line_id__in=old_ids).exists():raise ValidationError({'lines':'Downstream documents exist; source lines cannot be replaced.'})
    document.lines.all().delete()
    subtotal=tax=ZERO
    needs=bom_requirements(document.package) if document.package_id else {}
    for position,values in enumerate(lines,1):
        values=dict(values);item=values['item'];parent=values.get('source_line')
        if document.kind in ['receipt','return'] and parent:
            values['unit_price']=parent.unit_price;values['tax_percent']=parent.tax_percent
        quantity=values['quantity'] if document.kind=='purchase' else values['accepted_quantity'] if document.kind=='receipt' else values['quantity'] if document.kind=='return' and values['return_bucket']=='accepted' else ZERO
        base=money(quantity*values['unit_price']);taxation=money(base*values['tax_percent']/100)
        if base+taxation>=LIMIT:raise ValidationError({'lines':'Line value exceeds the supported financial limit.'})
        Line.objects.create(manufacturer=document.manufacturer,document=document,position=position,item_snapshot=engineering.item_snapshot(item),
            required_quantity=needs.get(item.pk,parent.quantity if parent else values['quantity']),base_amount=base,tax_amount=taxation,**values)
        subtotal+=base;tax+=taxation
    if subtotal+tax>=LIMIT:raise ValidationError({'lines':'Document total exceeds the supported financial limit.'})
    document.subtotal=subtotal;document.tax_amount=tax;document.total_amount=subtotal+tax;document.save()


@transaction.atomic
def create(tenant,user,values,client_request_id,request_hash):
    lock_tenant(tenant);lines=values.pop('lines',[])
    document=Document(manufacturer=tenant,created_by=user,reference=number(tenant,values['kind']),
        client_request_id=client_request_id,request_hash=request_hash,**values)
    check_identity(document)
    if document.package_id:
        if document.package.status!='released':raise ValidationError({'package':'Choose a currently released BOM.'})
        if Document.objects.filter(manufacturer=tenant,kind='request',package=document.package).exclude(status='cancelled').exists():
            raise ValidationError({'package':'A request already exists for this package. Continue with it instead of duplicating demand.'})
        older=Document.objects.filter(manufacturer=tenant,kind='request',package__order_line_id=document.package.order_line_id).exclude(package=document.package).exclude(status__in=['cancelled','closed'])
        if older.exists():
            raise ValidationError({'package':'An active request from an earlier engineering revision exists. Reconcile its POs and close/cancel the old demand before generating a replacement BOM request.'})
        document.source_snapshot=engineering.snapshot(document.package)
        if not lines:
            for item_id,quantity in bom_requirements(document.package).items():
                lines.append({'item':Item.objects.get(manufacturer=tenant,pk=item_id),'quantity':quantity,'accepted_quantity':ZERO,'lot':'','return_bucket':'accepted','unit_price':ZERO,'tax_percent':ZERO,'notes':''})
    if document.source_id:
        expected={'purchase':['approved'],'receipt':['issued'],'return':['posted']}[document.kind]
        if document.source.status not in expected:raise ValidationError({'source':'Source is not at the required approved/issued/posted stage.'})
        document.source_snapshot=snapshot(document.source)
        if document.kind=='purchase' and not lines:
            for parent in document.source.lines.select_related('item'):
                quantity=remaining(parent)
                if quantity>0:lines.append({'item':parent.item,'source_line':parent,'quantity':quantity,'accepted_quantity':ZERO,'lot':'','return_bucket':'accepted','unit_price':ZERO,'tax_percent':parent.item.tax_percent,'notes':''})
    if document.vendor and not document.vendor_snapshot:document.vendor_snapshot=vendor_snapshot(document.vendor)
    document.save();save_lines(document,lines);audit(document,user,'created')
    return document


def current_lines(document):
    return [{name:getattr(line,name) for name in ['item','source_line','quantity','accepted_quantity','lot','return_bucket','unit_price','tax_percent','notes']} for line in document.lines.select_related('item','source_line__item')]


def validate_submission(document):
    check_identity(document);errors={};kind=document.kind
    lines=current_lines(document)
    if not lines:errors['lines']='Add at least one line.'
    if document.document_date>timezone.localdate():errors['document_date']='Future-dated posting is not allowed.'
    if document.source and document.document_date<document.source.document_date:errors['document_date']='Cannot predate the source document.'
    if document.expected_date and document.expected_date<document.document_date:errors['expected_date']='Cannot predate the document.'
    if kind in ['request','purchase']:
        if not document.expected_date:errors['expected_date']='Enter the material need-by / expected delivery date.'
        if not document.package_id and not document.source_id and not document.notes.strip():errors['notes']='Explain this replenishment/ad-hoc purchase requirement.'
    if kind=='purchase':
        if not document.vendor_id or not document.vendor.active:errors['vendor']='Select an active supplier.'
        if not document.payment_terms.strip() or not document.delivery_terms.strip():errors['payment_terms']='Enter payment and delivery terms.'
        if any(line['unit_price']<=0 for line in lines):errors['lines']='Purchase prices must be positive before review.'
        if document.source and document.source.status!='approved':errors['source']='Purchase request is not open and approved.'
    if kind=='receipt':
        if document.source.status!='issued':errors['source']='Receipts require an issued purchase order with an open balance.'
        if not document.external_reference.strip():errors['external_reference']='Enter the supplier delivery-note / receipt reference.'
        if any(line['item'].item_type!='service' for line in lines) and not document.to_location_id:errors['to_location']='Select the receiving stock location.'
    if kind=='return':
        if document.source.status!='posted':errors['source']='Returns require a posted receipt.'
        if not document.from_location_id:errors['from_location']='Select the stock/inspection location goods are returned from.'
        if not document.external_reference.strip():errors['external_reference']='Enter the return challan / vendor communication reference.'
    if kind in ['adjustment','transfer'] and not document.notes.strip():errors['notes']='Document the stock change reason.'
    if kind=='adjustment' and not document.to_location_id:errors['to_location']='Select the stock location.'
    if kind=='transfer' and (not document.from_location_id or not document.to_location_id):errors['to_location']='Select source and destination locations.'
    for location in [document.from_location,document.to_location]:
        if location and not location.active:errors['location']='A selected stock location is inactive.'
    if errors:raise ValidationError(errors)
    validate_lines(document,lines)


def refresh_order(purchase,user):
    request=purchase.source
    complete=all(accepted(line)>=line.quantity for line in purchase.lines.all())
    old=purchase.status
    if purchase.status=='issued' and complete:purchase.status='closed'
    elif purchase.status=='closed' and not complete and not purchase.close_reason and not (request and request.close_reason):purchase.status='issued'
    if old!=purchase.status:
        purchase.version+=1;purchase.save();audit(purchase,user,'receipt_balance_updated')
    if request:
        complete=all(sum((accepted(child) for child in line.children.filter(document__kind='purchase').exclude(document__status__in=['cancelled','rejected'])),ZERO)>=line.quantity for line in request.lines.all())
        target='closed' if complete else 'approved'
        if request.status in ['approved','closed'] and request.status!=target and not request.close_reason:
            request.status=target;request.version+=1;request.save();audit(request,user,'fulfilment_updated')


def post(document,user):
    validate_submission(document)
    for line in document.lines.select_related('item','source_line__document','source_line__source_line__document'):
        kind=document.kind;item=line.item
        args={'tenant':document.manufacturer,'user':user,'item':item,'lot':line.lot,'source_kind':kind,
              'reason':line.notes or document.notes or document.external_reference or document.reference,'document':document}
        if kind=='receipt' and item.item_type!='service' and line.accepted_quantity:
            move_stock(location=document.to_location,quantity=line.accepted_quantity,source_key=f'supply:{line.pk}:receipt',**args)
        elif kind=='return' and line.return_bucket=='accepted':
            move_stock(location=document.from_location,quantity=-line.quantity,source_key=f'supply:{line.pk}:return',**args)
        elif kind=='adjustment':
            move_stock(location=document.to_location,quantity=line.quantity*(1 if document.adjustment_direction=='increase' else -1),source_key=f'supply:{line.pk}:adjust',**args)
        elif kind=='transfer':
            move_stock(location=document.from_location,quantity=-line.quantity,source_key=f'supply:{line.pk}:out',**args)
            move_stock(location=document.to_location,quantity=line.quantity,source_key=f'supply:{line.pk}:in',**args)
    document.status='posted';document.version+=1;document.save();audit(document,user,'posted')
    if document.kind=='receipt':refresh_order(document.source,user)
    elif document.kind=='return':refresh_order(document.source.source,user)
    if document.kind=='receipt' and document.lines.filter(accepted_quantity__gt=0).exclude(item__item_type='service').exists():sync_tracker(document,user,receiving=True)
    return document


@transaction.atomic
def transition(document,user,action,reason=''):
    old=document.status
    if action=='post' and old=='posted':return document
    if action in ['reject','withdraw','reopen','issue','post','close','cancel'] and not reason.strip():raise ValidationError({'reason':'Record a reason, approval or dispatch reference.'})
    if action=='submit' and old=='draft':validate_submission(document);document.status='submitted'
    elif action=='approve' and old=='submitted':validate_submission(document);document.status='approved'
    elif action=='reject' and old=='submitted':document.status='rejected'
    elif action=='withdraw' and old in ['submitted','approved'] or action=='reopen' and old=='rejected':
        if document.children.exists():raise ValidationError({'detail':'Retained downstream documents reference these source lines. Cancel an unused document chain and create a new request/order instead of rewriting its history.'})
        document.status='draft'
    elif action=='issue' and old=='approved' and document.kind=='purchase':
        validate_submission(document);document.status='issued'
    elif action=='post' and old=='approved' and document.kind in ['receipt','return','adjustment','transfer']:
        result=post(document,user);audit(document,user,'posting_reference',reason);return result
    elif action=='close' and old=='issued' and document.kind=='purchase':
        if document.children.exclude(status__in=['posted','cancelled']).exists():raise ValidationError({'detail':'Resolve pending receipt documents before closing the PO.'})
        document.status='closed';document.close_reason=reason
    elif action=='close' and old=='approved' and document.kind=='request':
        if document.children.exclude(status__in=['closed','cancelled','rejected']).exists():raise ValidationError({'detail':'Resolve open purchase orders before closing the remaining demand.'})
        document.status='closed';document.close_reason=reason
    elif action=='cancel' and old in ['draft','submitted','approved','issued','rejected']:
        if document.children.exclude(status='cancelled').exists():raise ValidationError({'detail':'Resolve downstream documents before cancellation. Posted receipts cannot be cancelled; use returns.'})
        document.status='cancelled'
    else:raise ValidationError({'status':f'{action} is not available for {document.kind} while {old}.'})
    document.version+=1;document.save();audit(document,user,action,reason)
    if action=='approve' and document.kind=='request' or action=='issue' and document.kind=='purchase':sync_tracker(document,user)
    return document
