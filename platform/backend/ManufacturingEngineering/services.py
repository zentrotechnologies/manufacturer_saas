from decimal import Decimal, ROUND_CEILING
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder, OrderEvent
from .models import Package, BOMLine, Drawing, Event, NumberSequence


def item_snapshot(item):
    return {'id':item.pk,'code':item.code,'name':item.name,'unit':item.unit,'item_type':item.item_type,
            'tracking':item.tracking,'specifications':item.specifications}


def lock_tenant(tenant):
    # One lock order for engineering graph changes, revisions and releases.
    sequence,_=NumberSequence.objects.select_for_update().get_or_create(manufacturer=tenant)
    return sequence


def number(tenant):
    sequence=lock_tenant(tenant);sequence.last_number+=1;sequence.save()
    return f'ENG/{timezone.localdate().year}/{sequence.last_number:05d}'


def snapshot(package):
    return {'reference':package.reference,'revision':package.revision,'version':package.version,'status':package.status,
        'kind':package.kind,'order_line_id':package.order_line_id,'output':package.output_snapshot,
        'title':package.title,'variant':package.variant,'specifications':package.specifications,
        'output_quantity':str(package.output_quantity),'design_required':package.design_required,
        'design_waiver':package.design_waiver,'customer_approval_required':package.customer_approval_required,
        'customer_approval_reference':package.customer_approval_reference,'release_notes':package.release_notes,
        'lines':[{'id':line.pk,'item':line.item_snapshot,'quantity':str(line.quantity),'scrap_percent':str(line.scrap_percent),
                  'supply_route':line.supply_route,'child_bom_id':line.child_bom_id,'operation':line.operation,'notes':line.notes} for line in package.lines.all()],
        'drawings':list(package.drawings.values('id','kind','drawing_number','drawing_revision','title','original_name','withdrawn','withdrawal_reason'))}


def audit(package,user,action,previous='',reason=''):
    Event.objects.create(manufacturer=package.manufacturer,package=package,actor=user,action=action,
        previous_status=previous,status=package.status,reason=reason,snapshot=snapshot(package))


def save_lines(package,lines):
    package.lines.all().delete()
    for index,values in enumerate(lines,1):
        BOMLine.objects.create(manufacturer=package.manufacturer,package=package,position=index,
            item_snapshot=item_snapshot(values['item']),**values)


def copy_lines(package):
    return [{'item':line.item,'quantity':line.quantity,'scrap_percent':line.scrap_percent,'supply_route':line.supply_route,
             'child_bom':line.child_bom,'operation':line.operation,'notes':line.notes} for line in package.lines.select_related('item','child_bom')]


def copy_drawings(source,target,user):
    for drawing in source.drawings.filter(kind='drawing',withdrawn=False):
        Drawing.objects.create(manufacturer=target.manufacturer,package=target,kind='drawing',drawing_number=drawing.drawing_number,
            drawing_revision=drawing.drawing_revision,title=drawing.title,file=drawing.file.name,
            original_name=drawing.original_name,content_type=drawing.content_type,size=drawing.size,uploaded_by=user)


def sync_tracker(package,user,released=False):
    if not package.order_line_id or not package.order_line.document.tracking_order_id: return
    document=package.order_line.document
    tracker=WorkOrder.objects.select_for_update().get(manufacturer=package.manufacturer,pk=document.tracking_order_id)
    tokens=['bill of material','bom'] if released else ['design','specification','engineering']
    if released:
        line_ids=set(document.items.values_list('id',flat=True))
        done=set(Package.objects.filter(manufacturer=package.manufacturer,order_line_id__in=line_ids,status='released').values_list('order_line_id',flat=True))
        if line_ids-done: return
    candidates=[i for i,stage in enumerate(tracker.stages) if any(token in stage.lower() for token in tokens)]
    if not candidates: return
    target=candidates[0]
    if target<=tracker.stage_index: return
    previous=tracker.stages[tracker.stage_index]
    tracker.stage_index=target;tracker.revision+=1;tracker.save()
    OrderEvent.objects.create(order=tracker,actor=user,previous_stage=previous,stage=tracker.stages[target])


@transaction.atomic
def create(tenant,user,values):
    lock_tenant(tenant)
    lines=values.pop('lines',[])
    template=values.get('template')
    existing=Package.objects.filter(manufacturer=tenant).exclude(status='cancelled')
    if values['kind']=='order': existing=existing.filter(order_line=values['order_line'])
    else: existing=existing.filter(kind='standard',output_item=values['output_item'],variant=values.get('variant',''))
    if existing.exists():
        raise ValidationError({'detail':'An engineering package already exists for this order line or standard item/variant. Open it and create a revision instead.'})
    package=Package.objects.create(manufacturer=tenant,created_by=user,reference=number(tenant),
        output_snapshot=item_snapshot(values['output_item']),**values)
    if template:
        if lines: raise ValidationError({'lines':'When using a template, first create the package, then edit its copied component lines.'})
        package.output_quantity=template.output_quantity
        package.specifications=package.specifications or template.specifications
        package.save()
        lines=copy_lines(template);copy_drawings(template,package,user)
    save_lines(package,lines);sync_tracker(package,user);audit(package,user,'created')
    return package


def validate_graph(package,require_drawings=True):
    errors={}
    if not package.output_item.active: errors['output_item']='Output item is inactive.'
    if not package.lines.exists(): errors['lines']='Add at least one component before submitting.'
    if package.order_line_id and (package.order_line.document.kind!='sales_order' or package.order_line.document.status!='confirmed'):
        errors['order_line']='A confirmed sales order is required.'
    if package.design_required and require_drawings and not package.drawings.filter(kind='drawing',withdrawn=False).exists():
        errors['drawings']='Upload at least one GA/technical drawing, or document a design waiver.'
    if not package.design_required and not package.design_waiver.strip(): errors['design_waiver']='Explain why a new drawing is not required.'
    visited_count=[0]

    def visit(current,path,depth=0):
        if depth>10: raise ValidationError({'lines':'BOM nesting exceeds 10 levels. Simplify the component structure.'})
        if current.output_item_id in path: raise ValidationError({'lines':'Circular BOM detected. An item cannot contain itself through a subassembly.'})
        next_path=path|{current.output_item_id}
        for line in current.lines.select_related('item','child_bom'):
            visited_count[0]+=1
            if visited_count[0]>1000: raise ValidationError({'lines':'BOM expansion exceeds 1000 components.'})
            if not line.item.active: errors['lines']=f'{line.item.code} is inactive.'
            if line.item_id in next_path: raise ValidationError({'lines':'Circular BOM detected.'})
            if line.item.supply_route not in ['mixed',line.supply_route]: errors['lines']=f'{line.item.code}: supply route no longer matches the item master.'
            if line.supply_route=='make':
                if not line.child_bom_id or line.child_bom.status!='released' or line.child_bom.output_item_id!=line.item_id:
                    errors['lines']=f'{line.item.code}: select a currently released matching standard BOM.'
                else: visit(line.child_bom,next_path,depth+1)
    visit(package,set())
    if errors: raise ValidationError(errors)
    material_plan(package)


@transaction.atomic
def transition(package,user,action,reason=''):
    old=package.status
    required_reason=['reject','reopen','withdraw','customer_approve','release','revise','cancel']
    if action in required_reason and not reason.strip(): raise ValidationError({'reason':'Enter a reason or approval/change reference.'})
    if action=='revise':
        if old not in ['released','rejected']: raise ValidationError({'status':'Only released or rejected packages can be revised.'})
        if package.revisions.exclude(status='cancelled').exists(): raise ValidationError({'detail':'A revision already exists. Continue with that revision.'})
        revision=Package.objects.create(manufacturer=package.manufacturer,created_by=user,reference=number(package.manufacturer),
            family=package.family,revision=package.revision+1,revision_of=package,kind=package.kind,order_line=package.order_line,
            template=package.template,output_item=package.output_item,output_snapshot=package.output_snapshot,variant=package.variant,
            title=package.title,specifications=package.specifications,output_quantity=package.output_quantity,
            design_required=package.design_required,design_waiver=package.design_waiver,
            customer_approval_required=package.customer_approval_required,release_notes=package.release_notes)
        save_lines(revision,copy_lines(package));copy_drawings(package,revision,user)
        package.version+=1;package.save()
        audit(revision,user,'revision_created',reason=reason);audit(package,user,'revision_started',old,reason)
        return revision
    if action=='submit' and old=='draft': validate_graph(package);package.status='submitted'
    elif action=='approve' and old=='submitted': validate_graph(package);package.status='approved'
    elif action=='reject' and old=='submitted': package.status='rejected'
    elif action=='reopen' and old=='rejected': package.status='draft'
    elif action=='withdraw' and old in ['submitted','approved','customer_approved']:
        package.status='draft';package.customer_approval_reference=''
        # Prior evidence remains retained but must not authorize the changed revision.
        package.drawings.filter(kind='evidence',withdrawn=False).update(withdrawn=True,withdrawal_reason='Approval invalidated by withdrawal to draft.')
    elif action=='customer_approve' and old=='approved' and package.customer_approval_required:
        if len(reason)>500: raise ValidationError({'reason':'Approval reference must be at most 500 characters.'})
        if not package.drawings.filter(kind='evidence',withdrawn=False).exists(): raise ValidationError({'evidence':'Upload the customer approval evidence before recording approval.'})
        package.customer_approval_reference=reason;package.status='customer_approved'
    elif action=='release' and (old=='customer_approved' or old=='approved' and not package.customer_approval_required):
        validate_graph(package)
        other=Package.objects.select_for_update().filter(manufacturer=package.manufacturer,status='released')
        if package.kind=='order': other=other.filter(order_line=package.order_line)
        else: other=other.filter(kind='standard',output_item=package.output_item,variant=package.variant)
        for previous in other:
            if previous.family!=package.family: raise ValidationError({'detail':'Another package is already released for this item/variant or sales-order line.'})
            previous.status='superseded';previous.version+=1;previous.save()
            audit(previous,user,'superseded','released',f'Replaced by {package.reference}: {reason}')
        package.status='released';package.release_notes=reason
    elif action=='cancel' and old in ['draft','submitted','approved','customer_approved','rejected']:
        package.status='cancelled'
    else: raise ValidationError({'status':f'{action.replace("_"," ")} is not available while this package is {old}.'})
    package.version+=1;package.save();audit(package,user,action,old,reason)
    if action=='release': sync_tracker(package,user,released=True)
    return package


def material_plan(package,quantity=None):
    """Read-only expansion; this does not reserve, buy or consume stock."""
    quantity=quantity or (package.order_line.quantity if package.order_line_id else package.output_quantity)
    rows=[]

    def expand(current,demand,depth,path):
        if depth>10 or len(rows)>=1000 or current.pk in path: raise ValidationError({'lines':'BOM expansion is cyclic or exceeds supported limits.'})
        for line in current.lines.select_related('item','child_bom'):
            if len(rows)>=1000: raise ValidationError({'lines':'BOM expansion exceeds 1000 components.'})
            exact=demand/current.output_quantity*line.quantity
            gross=exact*(1+line.scrap_percent/100)
            if gross>=Decimal('100000000000'):
                raise ValidationError({'lines':'Expanded requirements exceed 99,999,999,999 base units. Split the order or review BOM quantities.'})
            gross=gross.quantize(Decimal('1') if line.item_snapshot.get('tracking')=='serial' or line.item_snapshot.get('unit') in ['NOS','SET'] else Decimal('.001'),rounding=ROUND_CEILING)
            rows.append({'depth':depth,'item_id':line.item_id,'code':line.item_snapshot.get('code'),
                'name':line.item_snapshot.get('name'),'unit':line.item_snapshot.get('unit'),'net_quantity':str(exact.quantize(Decimal('.001'),rounding=ROUND_CEILING)),
                'required_quantity':str(gross),'supply_route':line.supply_route,'child_bom_id':line.child_bom_id,'package_id':current.pk})
            if line.supply_route=='make' and line.child_bom_id: expand(line.child_bom,gross,depth+1,path|{current.pk})
    expand(package,quantity,0,set())
    return {'output_quantity':str(quantity),'rows':rows,'note':'Planning quantities only. No stock has been reserved or moved.'}
