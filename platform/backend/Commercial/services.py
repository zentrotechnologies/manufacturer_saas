from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import OuterRef, Subquery, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from core.models import WorkOrder, Workflow
from .models import Document, Line, Event, NumberSequence
from .serializers import DocumentInput
from .aircare_pricing import calculate


def money(value):
    return value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def number(manufacturer, kind):
    year = timezone.localdate().year
    sequence, _ = NumberSequence.objects.select_for_update().get_or_create(manufacturer=manufacturer, kind=kind, year=year)
    sequence.last_number += 1
    sequence.save(update_fields=['last_number'])
    return f'{dict(enquiry="ENQ", quotation="QUO", sales_order="SO")[kind]}/{year}/{sequence.last_number:05d}'


def event(document, user, action, previous='', reason=''):
    Event.objects.create(manufacturer=document.manufacturer, document=document, actor=user,
        action=action, previous_status=previous, status=document.status, reason=reason,
        snapshot={'reference': document.reference, 'version': document.version, 'total': str(document.total_amount), 'details': DocumentInput(document).data})


def save_lines(document, items):
    document.items.all().delete()
    subtotal = discount = tax = Decimal('0')
    for position, values in enumerate(items, 1):
        aircare = document.manufacturer.slug == 'aircare'
        if aircare and values.get('aircare_details'):
            components = calculate(values)
            base = sum(part['gross'] for part in components)
            deduction = sum(part['discount'] for part in components)
            taxation = sum(part['tax'] for part in components)
        else:
            base = money(values['quantity'] * values['unit_price'])
            if aircare and document.kind in ('quotation', 'sales_order'):
                base += (values.get('supply') or Decimal('0')) + (values.get('installation') or Decimal('0'))
            deduction = money(base * values['discount_percent'] / 100)
            taxation = money((base - deduction) * values['tax_percent'] / 100)
        if (max(base, base-deduction+taxation) if aircare else base) >= Decimal('100000000000000'):
            raise ValidationError({'items': 'Line amount exceeds the supported limit.'})
        Line.objects.create(document=document, manufacturer=document.manufacturer, position=position,
            **values, base_amount=base, discount_amount=deduction, tax_amount=taxation,
            total_amount=base-deduction+taxation)
        subtotal += base; discount += deduction; tax += taxation
    document.subtotal, document.discount_amount, document.tax_amount = subtotal, discount, tax
    document.total_amount = subtotal - discount + tax + document.freight_amount
    if (max(subtotal, document.total_amount) if document.manufacturer.slug == 'aircare' else document.total_amount) >= Decimal('100000000000000'):
        raise ValidationError({'items': 'Document total exceeds the supported limit.'})
    document.save()


@transaction.atomic
def create(manufacturer, user, kind, values, source=None, revision_of=None):
    items = values.pop('items')
    document = Document.objects.create(manufacturer=manufacturer, created_by=user, kind=kind,
        reference=number(manufacturer, kind), source=source, revision_of=revision_of,
        revision_number=revision_of.revision_number+1 if revision_of else 1,
        total_amount=values.get('freight_amount',Decimal('0')), **values)
    save_lines(document, items)
    event(document, user, 'created')
    return document


def copy_values(document):
    values = {name: getattr(document, name) for name in DocumentInput.Meta.fields if name != 'items'}
    values['items'] = [{**{key:getattr(line,key) for key in ['description','specifications','hsn_code','unit','quantity','unit_price','supply','installation','discount_percent','tax_percent','fulfilment_route','aircare_details']}, 'item':line.item} for line in document.items.select_related('item')]
    return values


def validate_submit(document):
    errors = {}
    if not document.items.exists() and not (document.manufacturer.slug == 'aircare' and document.kind == 'enquiry'): errors['items'] = 'Add at least one line item.'
    if document.document_date > timezone.localdate(): errors['document_date'] = 'Future-dated documents cannot be submitted.'
    if not document.customer_email and not document.customer_phone: errors['customer_email'] = 'Provide a customer email or phone number.'
    if document.kind != 'enquiry':
        for field in ['billing_address','payment_terms','delivery_terms']:
            if not getattr(document, field).strip(): errors[field] = 'Required before submission.'
        if document.manufacturer.slug == 'aircare':
            for line in document.items.filter(unit_price__lte=0):
                info = line.aircare_details
                if info.get('scope') != 'client' and not Decimal(info.get('installation_rate', '0')):
                    errors['items'] = 'Enter a supply or installation rate for each included item.'
        elif document.items.filter(unit_price__lte=0).exists():
            errors['items'] = 'All priced items must have a positive unit price.'
    if document.kind == 'quotation' and (not document.valid_until or document.valid_until < timezone.localdate()):
        errors['valid_until'] = 'Provide a current or future quotation validity date.'
    for name in ['valid_until','requested_delivery','delivery_date']:
        value=getattr(document,name)
        if value and value<document.document_date: errors[name]='Cannot be before the document date.'
    if document.kind=='sales_order':
        for name in ['customer_po','customer_po_date','delivery_date','shipping_address']:
            if not getattr(document,name): errors[name]='Required for sales-order review and confirmation.'
        if document.source and document.source.kind=='quotation':
            keys=['description','unit','quantity','unit_price','supply','installation','discount_percent','tax_percent','item_id','fulfilment_route']
            if document.manufacturer.slug == 'aircare':
                keys.append('aircare_details')
            quoted=list(document.source.items.order_by('position').values(*keys))
            if 'aircare_details' in keys:
                quoted = [row for row in quoted if row['aircare_details'].get('scope') != 'client']
            ordered=list(document.items.order_by('position').values(*keys))
            if quoted!=ordered or document.currency!=document.source.currency or document.freight_amount!=document.source.freight_amount:
                errors['items']='Order pricing, quantities and currency must match the accepted quotation. Revise and obtain customer acceptance for commercial changes.'
    if errors: raise ValidationError(errors)


def document_register(queryset, deleted_only=False):
    latest=Event.objects.filter(document_id=OuterRef('pk'),action__in=['delete','restore']).order_by('-id').values('action')[:1]
    queryset=queryset.annotate(deletion_state=Subquery(latest))
    return queryset.filter(deletion_state='delete') if deleted_only else queryset.filter(Q(deletion_state__isnull=True)|~Q(deletion_state='delete'))


def deleted(document):
    return document.events.filter(action__in=['delete','restore']).order_by('-id').values_list('action',flat=True).first() == 'delete'


def draft_delete_allowed(document):
    return (document.kind == 'enquiry' and document.status == 'draft'
        and not document.source_id and not document.revision_of_id and not document.tracking_order_id
        and not document.conversions.exists() and not document.revisions.exists()
        and not document.events.exclude(action__in=['created','edited','attachment_added','delete','restore']).exists())


@transaction.atomic
def remove_enquiry(document, user, reason):
    if not reason or not 10 <= len(reason.strip()) <= 2000:
        raise ValidationError({'reason':'Explain the deletion in 10 to 2000 characters.'})
    if not draft_delete_allowed(document):
        raise ValidationError({'detail':'Only unused draft enquiries can be deleted. Reviewed or linked documents must use the controlled cancellation workflow.'})
    previous=document.status;document.status='cancelled';document.version+=1;document.save()
    event(document,user,'delete',previous,reason.strip())
    return document


@transaction.atomic
def restore_enquiry(document, user, reason):
    if document.kind!='enquiry' or document.status!='cancelled' or not deleted(document):
        raise ValidationError({'detail':'Only deleted draft enquiries can be restored.'})
    if not reason or not 10 <= len(reason.strip()) <= 2000:
        raise ValidationError({'reason':'Explain the restoration in 10 to 2000 characters.'})
    if document.conversions.exists() or document.revisions.exists() or document.tracking_order_id:
        raise ValidationError({'detail':'Linked documents cannot be restored as unused enquiries.'})
    previous=document.status;document.status='draft';document.version+=1;document.save()
    event(document,user,'restore',previous,reason.strip())
    return document


TRANSITIONS = {
    'enquiry': {'submit': ('draft','submitted'), 'qualify': ('submitted','qualified'), 'reject': ('submitted','rejected')},
    'quotation': {'submit': ('draft','submitted'), 'approve': ('submitted','approved'), 'reject': ('submitted','rejected'),
                  'issue': ('approved','issued'), 'accept': ('issued','accepted'), 'decline': ('issued','rejected')},
    'sales_order': {'submit': ('draft','submitted'), 'approve': ('submitted','approved'), 'reject': ('submitted','rejected'),
                    'confirm': ('approved','confirmed')},
}


@transaction.atomic
def transition(document, user, action, reason=''):
    previous = document.status
    if action == 'withdraw':
        if previous not in ['submitted','approved'] or not reason.strip():
            raise ValidationError({'reason':'Only submitted/approved documents can be returned to draft, with a reason. Issued quotations require a revision.'})
        target='draft'
    elif action == 'cancel':
        if document.status in ['cancelled','superseded','confirmed'] or document.conversions.exclude(status='cancelled').exists():
            raise ValidationError({'action': 'This document cannot be cancelled. Downstream documents must be resolved first.'})
        if not reason.strip(): raise ValidationError({'reason': 'Explain why this document is cancelled.'})
        target = 'cancelled'
    elif action == 'reopen':
        if previous != 'rejected' or document.kind == 'quotation':
            raise ValidationError({'action': 'Only rejected enquiries/orders can be reopened. Revise a rejected quotation.'})
        if not reason.strip(): raise ValidationError({'reason': 'Provide the reason for reopening.'})
        target = 'draft'
    else:
        route = TRANSITIONS[document.kind].get(action)
        if not route or previous != route[0]: raise ValidationError({'action': 'This action is not available at the current document status.'})
        target = route[1]
        if action == 'submit': validate_submit(document)
        if action in ['reject','decline'] and not reason.strip(): raise ValidationError({'reason': 'Provide a rejection reason.'})
        if action=='accept' and not reason.strip(): raise ValidationError({'reason':'Record the customer acceptance reference.'})
        if action == 'accept' and document.valid_until < timezone.localdate(): raise ValidationError({'valid_until': 'The quotation has expired. Create a revision.'})
        if action == 'confirm':
            if not document.customer_po.strip() or not document.customer_po_date or not document.delivery_date:
                raise ValidationError({'customer_po': 'Customer PO/reference, PO date and promised delivery date are required for confirmation.'})
            if document.delivery_date < timezone.localdate(): raise ValidationError({'delivery_date': 'Promised delivery cannot be in the past.'})
            if document.customer_po_date>timezone.localdate(): raise ValidationError({'customer_po_date':'PO date cannot be in the future.'})
            if not document.shipping_address.strip(): raise ValidationError({'shipping_address':'Provide the delivery address.'})
            workflow = Workflow.objects.filter(manufacturer=document.manufacturer).order_by('-version','id').first()
            if not workflow or 'Sales order confirmation' not in workflow.stages:
                raise ValidationError({'workflow': 'Configure a manufacturing workflow with a Sales order confirmation stage.'})
            if WorkOrder.objects.filter(manufacturer=document.manufacturer,reference=document.reference).exists():
                raise ValidationError({'reference':'A tracker already uses this order reference. Resolve the conflict before confirmation.'})
            document.tracking_order = WorkOrder.objects.create(manufacturer=document.manufacturer,
                reference=document.reference, customer=document.customer_name, product=document.subject,
                stages=workflow.stages, stage_index=workflow.stages.index('Sales order confirmation'))
    document.status = target; document.version += 1; document.save()
    event(document, user, action, previous, reason)
    return document


@transaction.atomic
def convert(document, user, revision=False):
    if revision:
        if document.kind != 'quotation' or document.status not in ['issued','rejected','accepted']:
            raise ValidationError({'action': 'Only issued or rejected quotations can be revised.'})
        if document.conversions.exclude(status='cancelled').exists():
            raise ValidationError({'action':'Resolve active sales orders before revising their quotation.'})
        target, source = 'quotation', document.source
    else:
        rules = {('enquiry','qualified'): 'quotation', ('quotation','accepted'): 'sales_order'}
        target = rules.get((document.kind,document.status))
        if not target: raise ValidationError({'action': 'Qualify the enquiry or record quotation acceptance before conversion.'})
        existing = document.conversions.filter(kind=target).exclude(status='cancelled').first()
        if existing: return existing
        source = document
    values = copy_values(document)
    if target == 'sales_order' and document.manufacturer.slug == 'aircare':
        # Retain external scope on the accepted offer, never create fulfilment obligations.
        values['items'] = [row for row in values['items'] if row['aircare_details'].get('scope') != 'client']
        if not values['items']:
            raise ValidationError({'items': 'An order needs at least one included item.'})
    values['document_date'] = timezone.localdate()
    if target == 'quotation': values['valid_until'] = None
    child = create(document.manufacturer,user,target,values,source=source,revision_of=document if revision else None)
    if not revision and target == 'sales_order' and child.total_amount != document.total_amount:
        raise ValidationError({'items': 'The accepted quotation uses earlier pricing. Create and approve a quotation revision including Supply and Installation before creating the sales order.'})
    if revision:
        old = document.status; document.status='superseded'; document.version+=1; document.save()
        event(document,user,'revised',old,child.reference)
    else:
        document.version+=1; document.save()
        event(document,user,'converted',document.status,child.reference)
    return child
