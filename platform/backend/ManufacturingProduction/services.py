from decimal import Decimal,ROUND_CEILING
from django.db import transaction
from django.db.models import Sum,F
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder,OrderEvent
from ManufacturingMasters.models import Item
from ManufacturingEngineering.models import Package,BOMLine
from ManufacturingSupply.models import Balance,Location
from ManufacturingSupply import services as stock
from .models import Job,Material,Operation,Reservation,MaterialEntry,OperationEntry,OutputReport,Event,NumberSequence

ZERO=Decimal('0')
ACTIVE=['released','in_progress']


def total(qs,field):return qs.aggregate(value=Sum(field,default=0))['value']


def rounded(item_snapshot,quantity):
    quantum=Decimal('1') if item_snapshot.get('tracking')=='serial' or item_snapshot.get('unit') in ['NOS','SET'] else Decimal('.001')
    result=Decimal(quantity).quantize(quantum,rounding=ROUND_CEILING)
    if result>=Decimal('100000000000'):raise ValidationError({'quantity':'Production quantities exceed the supported limit. Split the job.'})
    return result


def material_totals(material):
    totals={row['kind']:row['amount'] for row in material.entries.values('kind').annotate(amount=Sum('quantity'))}
    for kind in ['issue','return','consume','scrap']:totals.setdefault(kind,ZERO)
    totals['reserved']=total(material.reservations.all(),'remaining')
    totals['wip']=totals['issue']-totals['return']-totals['consume']-totals['scrap']
    return totals


def issue_remaining(issue):return issue.quantity-total(issue.dispositions.all(),'quantity')


def job_totals(job):
    posted=job.outputs.filter(status='posted')
    return {'received':total(posted,'accepted_quantity'),'quality_scrap':total(posted,'scrap_quantity'),
        'operation_scrap':total(job.operation_entries.filter(kind='production'),F('quantity')-F('good_quantity')),
        'rework_open':total(posted,'rework_quantity')-total(posted.filter(parent__isnull=False),'quantity'),
        'reported':total(job.outputs.filter(parent__isnull=True).exclude(status='cancelled'),'quantity')}


def operation_totals(operation):
    entries=operation.entries.filter(kind='production')
    return {'processed':total(entries,'quantity'),'good':total(entries,'good_quantity'),
        'scrap':total(entries,F('quantity')-F('good_quantity')),'minutes':total(operation.entries.all(),'minutes')}


def snapshot(job):
    totals=job_totals(job)
    return {'reference':job.reference,'status':job.status,'version':job.version,'package_id':job.package_id,
        'output':job.source_snapshot.get('output',{}),'quantity':str(job.quantity),'planned_start':str(job.planned_start),
        'due_date':str(job.due_date),'instructions':job.instructions,'completion_notes':job.completion_notes,'unproduced_quantity':str(job.unproduced_quantity),
        'totals':{key:str(value) for key,value in totals.items()},
        'materials':[{'id':m.pk,'item':m.item_snapshot,'net':str(m.net_quantity),'planned':str(m.planned_quantity),
            'operation_position':m.operation_position,'totals':{key:str(value) for key,value in material_totals(m).items()}} for m in job.materials.all()],
        'operations':[{'id':op.pk,'position':op.position,'name':op.name,'assignee_id':op.assignee_id,
            **{key:str(value) for key,value in operation_totals(op).items()}} for op in job.operations.all()]}


def audit(job,user,action,reason=''):
    Event.objects.create(manufacturer=job.manufacturer,job=job,actor=user,action=action,reason=reason,snapshot=snapshot(job))


def changed(job,user,action,reason=''):
    job.version+=1;job.save();audit(job,user,action,reason)


def number(tenant):
    sequence,_=NumberSequence.objects.select_for_update().get_or_create(manufacturer=tenant)
    sequence.last_number+=1;sequence.save()
    return f'JOB/{timezone.localdate().year}/{sequence.last_number:05d}'


def production_commitment(jobs):
    result=ZERO
    for job in jobs.exclude(status='cancelled'):
        result+=job_totals(job)['received'] if job.status in ['completed','closed'] else job.quantity
    return result


def order_available(order_line,excluding=None):
    """Net accepted order output against evidenced transit loss/returned scrap.

    Inspected good returns remain reusable stock and do not authorize duplicate
    manufacturing. Credits follow only this order's original production output.
    """
    from ManufacturingFulfilment.models import PackLine
    jobs=Job.objects.filter(manufacturer=order_line.manufacturer,order_line=order_line,parent_material__isnull=True)
    if excluding:jobs=jobs.exclude(pk=excluding)
    used=production_commitment(jobs)
    losses=PackLine.objects.filter(manufacturer=order_line.manufacturer,order_line=order_line,
        output__job__order_line=order_line,output__job__parent_material__isnull=True)
    credit=sum((line.order_reopened_quantity-line.output_reusable_quantity for line in losses),ZERO)
    return max(ZERO,order_line.quantity-max(ZERO,used-credit))


def validate_capacity(job):
    item=job.output_item
    if item.unit in ['NOS','SET'] and job.quantity%1:raise ValidationError({'quantity':'NOS/SET output requires a whole-number planned quantity.'})
    if not item.active or item.supply_route not in ['make','mixed']:raise ValidationError({'package':'Output item must be active and support manufacturing.'})
    if job.parent_material_id:
        parent=job.parent_material
        if parent.job.status in ['cancelled','completed','closed']:raise ValidationError({'parent_material':'Parent job is no longer open for child production.'})
        if parent.child_bom_id!=job.package_id or parent.item_id!=item.pk:raise ValidationError({'parent_material':'Child job must use the BOM and output item fixed in the parent material snapshot.'})
        used=production_commitment(parent.child_jobs.exclude(pk=job.pk))
        if job.quantity+used>parent.planned_quantity:raise ValidationError({'quantity':'Child jobs exceed the parent component requirement. Use existing stock or reconcile the parent plan.'})
    elif job.order_line_id:
        if job.quantity>order_available(job.order_line,job.pk):raise ValidationError({'quantity':'Open plans plus accepted completed output exceed the order demand after evidenced transit loss/returned scrap. Reuse inspected good returns instead of manufacturing them twice.'})
    elif not job.instructions.strip():raise ValidationError({'instructions':'Explain this standard-BOM stock replenishment job.'})


def save_operations(job,operations,material_steps=None):
    if not operations or len(operations)>50:raise ValidationError({'operations':'Define between 1 and 50 ordered operations.'})
    job.operations.all().delete()
    for position,values in enumerate(operations,1):Operation.objects.create(manufacturer=job.manufacturer,job=job,position=position,**values)
    if material_steps is not None:
        ids=set(job.materials.values_list('id',flat=True))
        supplied={row['material'] for row in material_steps}
        if supplied!=ids or len(supplied)!=len(material_steps):raise ValidationError({'material_steps':'Assign every material to exactly one operation.'})
        for row in material_steps:
            if not 1<=row['operation_position']<=len(operations):raise ValidationError({'material_steps':'Choose a valid operation position.'})
            job.materials.filter(pk=row['material']).update(operation_position=row['operation_position'])
    elif job.materials.filter(operation_position__gt=len(operations)).exists():
        raise ValidationError({'material_steps':'Reassign materials before removing their operations.'})


def scale_materials(job):
    divisor=Decimal(job.source_snapshot['output_quantity'])
    for material in job.materials.all():
        source=next(row for row in job.source_snapshot['lines'] if row['id']==material.source_line_id)
        exact=job.quantity/divisor*Decimal(source['quantity'])
        material.net_quantity=rounded(material.item_snapshot,exact)
        material.planned_quantity=rounded(material.item_snapshot,exact*(1+Decimal(source['scrap_percent'])/100))
        material.save()


@transaction.atomic
def create(tenant,user,values,key,request_hash):
    stock.lock_tenant(tenant)
    package=values['package'];parent=values.get('parent_material')
    if package.status!='released' and not (parent and package.status=='superseded' and parent.child_bom_id==package.pk):
        raise ValidationError({'package':'Choose a released BOM; child jobs may use the exact retained revision referenced by their open parent.'})
    if parent and parent.supply_route!='make':raise ValidationError({'parent_material':'Only Make components can create child production.'})
    operations=values.pop('operations',None)
    job=Job(manufacturer=tenant,created_by=user,reference=number(tenant),output_item=package.output_item,
        order_line=parent.job.order_line if parent else package.order_line,source_snapshot=stock.engineering.snapshot(package),
        client_request_id=key,request_hash=request_hash,**values)
    validate_capacity(job);job.save()
    names=[]
    for row in job.source_snapshot['lines']:
        name=row.get('operation','').strip()
        if name and name not in names:names.append(name)
    if not names:names=['Manufacture / assemble']
    defaults=[{'name':name,'instructions':'','assignee':None} for name in names]
    initial=operations or defaults
    save_operations(job,initial)
    for position,row in enumerate(job.source_snapshot['lines'],1):
        item=get_item(tenant,row['item']['id'])
        operation_position=next((i for i,op in enumerate(initial,1) if op['name']==row.get('operation')),len(initial))
        Material.objects.create(manufacturer=tenant,job=job,source_line_id=row['id'],item=item,item_snapshot=row['item'],
            position=position,operation_position=operation_position,net_quantity=1,planned_quantity=1,
            supply_route=row['supply_route'],child_bom_id=row['child_bom_id'])
    scale_materials(job);audit(job,user,'created')
    return job


def get_item(tenant,item_id):
    return Item.objects.get(manufacturer=tenant,pk=item_id)


def validate_plan(job):
    validate_capacity(job)
    if job.due_date<job.planned_start:raise ValidationError({'due_date':'Due date cannot precede planned start.'})
    if not job.output_location.active:raise ValidationError({'output_location':'Choose an active output store.'})
    if not job.parent_material_id and job.package.status!='released':raise ValidationError({'package':'This BOM was superseded before job release. Reconcile the draft and use the currently released engineering revision.'})
    if not job.materials.exists() or not job.operations.exists():raise ValidationError({'detail':'A job requires component materials and ordered operations.'})
    positions=set(job.operations.values_list('position',flat=True))
    for material in job.materials.select_related('item'):
        if not material.item.active:raise ValidationError({'materials':f'{material.item.code} is inactive.'})
        if material.operation_position not in positions:raise ValidationError({'materials':'Assign each material to an existing operation.'})


def sync_tracker(job,user):
    if not job.order_line_id or not job.order_line.document.tracking_order_id:return
    tracker=WorkOrder.objects.select_for_update().get(manufacturer=job.manufacturer,pk=job.order_line.document.tracking_order_id)
    candidates=[i for i,stage in enumerate(tracker.stages) if any(token in stage.lower() for token in ['production','assembly / material','material issue'])]
    if not candidates or candidates[0]<=tracker.stage_index:return
    previous=tracker.stages[tracker.stage_index];tracker.stage_index=candidates[0];tracker.revision+=1;tracker.save()
    OrderEvent.objects.create(order=tracker,actor=user,previous_stage=previous,stage=tracker.stages[tracker.stage_index])


def required_consumption(job,material,reported=None):
    committed=job_totals(job)['reported'] if reported is None else reported
    scrap=total(job.operation_entries.filter(kind='production',operation__position__gte=material.operation_position),F('quantity')-F('good_quantity'))
    return rounded(material.item_snapshot,material.net_quantity*(committed+scrap)/job.quantity)


def validate_complete(job,short=False):
    totals=job_totals(job)
    if job.outputs.exclude(status__in=['posted','cancelled']).exists() or totals['rework_open']:
        raise ValidationError({'outputs':'Resolve every pending inspection/rework report before completion.'})
    disposed=totals['received']+totals['quality_scrap']+totals['operation_scrap']
    if disposed>job.quantity or disposed<job.quantity and not short:
        raise ValidationError({'outputs':'Accepted output plus quality/operation scrap must account for the complete planned quantity.'})
    previous_target=disposed if short else job.quantity
    for operation in job.operations.all():
        done=operation_totals(operation)
        if done['processed']!=previous_target:raise ValidationError({'operations':'Complete the ordered operation quantities before completing the job.'})
        previous_target=done['good']
    for material in job.materials.all():
        values=material_totals(material)
        if values['reserved'] or values['wip']:raise ValidationError({'materials':'Release remaining reservations and consume, scrap or return every issued WIP quantity.'})
        if values['consume']<required_consumption(job,material):raise ValidationError({'materials':f'{material.item_snapshot["code"]}: record the materials actually consumed at its operation.'})
    job.unproduced_quantity=job.quantity-disposed


@transaction.atomic
def transition(job,user,action,reason=''):
    old=job.status
    if action not in ['submit','approve'] and not reason.strip():raise ValidationError({'reason':'Record the approval, completion or change reason.'})
    if action=='submit' and old=='draft':validate_plan(job);job.status='submitted'
    elif action=='approve' and old=='submitted':validate_plan(job);job.status='approved'
    elif action=='release' and old=='approved':validate_plan(job);job.status='released'
    elif action=='start' and old=='released':
        if not any(material_totals(m)['issue']>material_totals(m)['return'] for m in job.materials.all()):raise ValidationError({'materials':'Issue actual materials before starting production.'})
        job.status='in_progress'
    elif action=='reject' and old=='submitted':job.status='rejected'
    elif action=='reopen' and old=='rejected' or action=='withdraw' and old in ['submitted','approved']:job.status='draft'
    elif action=='complete' and old=='in_progress':validate_complete(job);job.status='completed';job.completion_notes=reason
    elif action=='short_complete' and old=='in_progress':
        if len(reason.strip())<20:raise ValidationError({'reason':'Explain the unproduced remainder in at least 20 characters.'})
        validate_complete(job,short=True);job.status='completed';job.completion_notes=reason
    elif action=='close' and old=='completed':job.status='closed';job.completion_notes=reason
    elif action=='cancel' and old in ['draft','submitted','approved','released','in_progress','rejected']:
        if job.operation_entries.exists() or job.outputs.exists():raise ValidationError({'detail':'Production/quality facts exist. Complete their disposition rather than cancelling the job.'})
        if Job.objects.filter(parent_material__job=job).exclude(status__in=['cancelled','completed','closed']).exists():raise ValidationError({'children':'Resolve active child production jobs first.'})
        if any(material_totals(m)['wip'] or material_totals(m)['reserved'] or material_totals(m)['consume'] or material_totals(m)['scrap'] for m in job.materials.all()):raise ValidationError({'materials':'Return all issued material and release reservations before cancelling.'})
        job.status='cancelled'
    else:raise ValidationError({'status':f'{action} is not available while this job is {old}.'})
    changed(job,user,action,reason)
    if action=='start':sync_tracker(job,user)
    return job


def authorize_variance(material,quantity,values):
    if quantity<=material.planned_quantity:return False
    if not values.get('variance_authorized') or len(values['reason'].strip())<20:
        raise ValidationError({'variance_authorized':'Exceeding the planned material allowance requires explicit Manufacturer Admin authorization and a detailed reason (20+ characters).'})
    return True


@transaction.atomic
def material_action(job,material,user,values,key,request_hash):
    if job.status not in ACTIVE:raise ValidationError({'status':'Release the job before reserving or issuing materials.'})
    kind=values['action'];quantity=values['quantity'];reason=values['reason']
    if material.item_snapshot.get('unit') in ['NOS','SET'] and quantity%1:raise ValidationError({'quantity':'NOS/SET materials use whole quantities.'})
    if kind in ['consume','scrap'] and job.status!='in_progress':raise ValidationError({'status':'Start production before recording consumption/scrap.'})
    entry_args={'manufacturer':job.manufacturer,'job':job,'material':material,'kind':kind,'quantity':quantity,
        'reason':reason,'actor':user,'client_request_id':key,'request_hash':request_hash}
    with stock.posting_scope():
        if kind=='reserve':
            balance=values.get('balance')
            if not balance or balance.item_id!=material.item_id:raise ValidationError({'balance':'Choose available stock for this component.'})
            balance=Balance.objects.select_for_update().select_related('location','item').get(pk=balance.pk,manufacturer=job.manufacturer)
            if not balance.location.active or not balance.item.active:raise ValidationError({'balance':'Item and location must be active.'})
            if quantity>balance.quantity-balance.reserved:raise ValidationError({'quantity':'Insufficient unreserved stock.'})
            stats=material_totals(material)
            authorized=authorize_variance(material,stats['issue']-stats['return']+stats['reserved']+quantity,values)
            reservation=Reservation.objects.create(manufacturer=job.manufacturer,material=material,balance=balance,quantity=quantity,remaining=quantity,created_by=user)
            balance.reserved+=quantity;balance.version+=1;balance.save()
            entry=MaterialEntry.objects.create(**entry_args,reservation=reservation,location=balance.location,lot=balance.lot,variance_authorized=authorized)
        elif kind in ['release','issue']:
            reservation=values.get('reservation')
            if not reservation or reservation.material_id!=material.pk:raise ValidationError({'reservation':'Select a reservation for this material.'})
            reservation=Reservation.objects.select_for_update().select_related('balance__location').get(pk=reservation.pk,manufacturer=job.manufacturer)
            if quantity>reservation.remaining:raise ValidationError({'quantity':'Quantity exceeds the remaining reservation.'})
            balance=Balance.objects.select_for_update().get(pk=reservation.balance_id,manufacturer=job.manufacturer)
            reservation.remaining-=quantity;reservation.save();balance.reserved-=quantity;balance.version+=1;balance.save()
            authorized=reservation.entries.filter(kind='reserve',variance_authorized=True).exists()
            entry=MaterialEntry.objects.create(**entry_args,reservation=reservation,location=reservation.balance.location,lot=balance.lot,variance_authorized=authorized)
            if kind=='issue':stock.move_stock(job.manufacturer,user,material.item,reservation.balance.location,balance.lot,-quantity,'production_issue',f'production:{job.pk}:material:{entry.pk}',reason,reference_label=job.reference)
        else:
            issue=values.get('source_issue')
            if not issue or issue.material_id!=material.pk or issue.kind!='issue':raise ValidationError({'source_issue':'Choose the original issue for this material/lot.'})
            if quantity>issue_remaining(issue):raise ValidationError({'quantity':'Quantity exceeds unconsumed WIP for this issue.'})
            authorized=authorize_variance(material,material_totals(material)['consume']+quantity,values) if kind=='consume' else False
            destination=values.get('location') if kind=='return' else issue.location
            if kind=='return' and not destination:raise ValidationError({'location':'Choose an active return stock location.'})
            entry=MaterialEntry.objects.create(**entry_args,source_issue=issue,location=destination,lot=issue.lot,variance_authorized=authorized)
            if kind=='return':stock.move_stock(job.manufacturer,user,material.item,destination,issue.lot,quantity,'production_return',f'production:{job.pk}:material:{entry.pk}',reason,reference_label=job.reference)
    changed(job,user,'material_'+kind,reason)
    return entry


@transaction.atomic
def log_operation(job,operation,user,values,key,request_hash):
    if job.status!='in_progress':raise ValidationError({'status':'Operations can be reported only while production is in progress.'})
    quantity=values['quantity'];good=values['good_quantity'];kind=values['kind'];source=values.get('source_output')
    if job.source_snapshot['output'].get('unit') in ['NOS','SET'] and (quantity%1 or good%1):raise ValidationError({'quantity':'NOS/SET operation quantities must be whole numbers.'})
    previous=job.operations.filter(position__lt=operation.position).order_by('-position').first()
    if kind=='production':
        if source:raise ValidationError({'source_output':'Only rework logs link an output report.'})
        limit=operation_totals(previous)['good'] if previous else job.quantity
        processed=operation_totals(operation)['processed']
        if processed+quantity>limit:raise ValidationError({'quantity':'Operation quantity exceeds the available good quantity from the preceding operation / job plan.'})
        if good<quantity and not values.get('notes','').strip():raise ValidationError({'notes':'Document the operation scrap reason.'})
    else:
        if not source or source.job_id!=job.pk or source.status!='posted' or not source.rework_quantity:raise ValidationError({'source_output':'Choose a posted rework disposition from this job.'})
        if good!=quantity:raise ValidationError({'good_quantity':'For rework, record processed candidates here; classify any final scrap during quality inspection.'})
        limit=total(previous.entries.filter(kind='rework',source_output=source),'good_quantity') if previous else source.rework_quantity
        processed=total(operation.entries.filter(kind='rework',source_output=source),'quantity')
        if processed+quantity>limit:raise ValidationError({'quantity':'Rework exceeds the original rework quantity or preceding rework operation.'})
    entry=OperationEntry.objects.create(manufacturer=job.manufacturer,job=job,operation=operation,actor=user,
        client_request_id=key,request_hash=request_hash,**values)
    changed(job,user,'operation_'+kind,values.get('notes',''))
    return entry


@transaction.atomic
def create_output(job,user,values,key,request_hash):
    if job.status!='in_progress':raise ValidationError({'status':'Start production before reporting output.'})
    quantity=values['quantity'];parent=values.get('parent');lot=values.get('lot','')
    stock.stock_key(job.output_item,lot,quantity)
    final=job.operations.order_by('-position').first()
    if parent:
        if parent.job_id!=job.pk or parent.status!='posted' or not parent.rework_quantity:raise ValidationError({'parent':'Select an open rework report from this job.'})
        used=total(parent.rework_outputs.exclude(status='cancelled'),'quantity')
        if used+quantity>parent.rework_quantity:raise ValidationError({'quantity':'This exceeds remaining rework candidates.'})
        if lot!=parent.lot:raise ValidationError({'lot':'Retain the original lot/serial identity during rework.'})
        processed=total(final.entries.filter(kind='rework',source_output=parent),'good_quantity')
        if used+quantity>processed:raise ValidationError({'operations':'Report the final rework operation before quality reporting.'})
    else:
        if job.output_item.tracking=='serial' and OutputReport.objects.filter(manufacturer=job.manufacturer,job__output_item=job.output_item,parent__isnull=True,lot=lot).exclude(status='cancelled').exists():
            raise ValidationError({'lot':'This serial number already identifies a retained production output. Use the original report for rework or choose the correct new serial.'})
        reported=job_totals(job)['reported']+quantity
        if reported>operation_totals(final)['good']:raise ValidationError({'quantity':'Report the final operation good quantity before recording this output.'})
        for material in job.materials.all():
            if material_totals(material)['consume']<required_consumption(job,material,reported):raise ValidationError({'materials':f'Record actual consumption of {material.item_snapshot["code"]} for this output first.'})
    report=OutputReport.objects.create(manufacturer=job.manufacturer,job=job,created_by=user,
        client_request_id=key,request_hash=request_hash,**values)
    changed(job,user,'output_reported')
    return report


@transaction.atomic
def inspect_output(job,report,user,values):
    if job.status!='in_progress' or report.status!='pending':raise ValidationError({'status':'Only pending output may be inspected in an open production job.'})
    if sum((values[name] for name in ['accepted_quantity','scrap_quantity','rework_quantity']),ZERO)!=report.quantity:
        raise ValidationError({'quantity':'Accepted + scrap + rework must equal the reported quantity.'})
    if job.output_item.unit in ['NOS','SET'] and any(values[name]%1 for name in ['accepted_quantity','scrap_quantity','rework_quantity']):raise ValidationError({'quantity':'NOS/SET quality dispositions must be whole numbers.'})
    for key,value in values.items():setattr(report,key,value)
    report.status='inspected';report.inspected_by=user;report.inspected_at=timezone.now();report.save()
    changed(job,user,'output_inspected',report.inspection_notes)
    return report


@transaction.atomic
def post_output(job,report,user,reason):
    if report.status=='posted':return report
    if job.status!='in_progress' or report.status!='inspected':raise ValidationError({'status':'Inspect output before posting accepted goods.'})
    if report.accepted_quantity:
        stock.move_stock(job.manufacturer,user,job.output_item,report.location,report.lot,report.accepted_quantity,
            'production_output',f'production:{job.pk}:output:{report.pk}',reason,reference_label=job.reference)
    report.status='posted';report.save();changed(job,user,'output_posted',reason)
    return report
