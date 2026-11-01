from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import Manufacturer, Membership, Workflow, WorkOrder, OrderEvent
from .tenancy import set_context


def membership(user, slug):
    # Platform superusers manage configuration only; business access is explicit.
    member = get_object_or_404(Membership, user=user, user__is_active=True, active=True,
        manufacturer__slug=slug, manufacturer__active=True)
    set_context(user.pk, member.manufacturer_id)
    from PlatformAccess.access import allowed
    if not allowed(member.manufacturer):
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('Manufacturer access is unavailable. Contact your administrator.')
    return member


def serialize(order):
    commercial = getattr(order, 'commercial_document', None)
    return {'id': order.pk, 'reference': order.reference, 'customer': order.customer,
        'product': order.product, 'stages': order.stages,
        'stage_index': order.stage_index, 'stage': order.stages[order.stage_index],
        'revision': order.revision, 'commercial_document_id': commercial.pk if commercial else None}


@api_view(['GET'])
def manufacturers(request):
    qs = Manufacturer.objects.all() if request.user.is_superuser else Manufacturer.objects.filter(
        membership__user=request.user, membership__active=True, active=True)
    return Response(list(qs.values('name', 'slug', 'industry', 'website', 'active')))


@api_view(['GET', 'POST'])
def orders(request, tenant):
    member = membership(request.user, tenant)
    if request.method == 'GET':
        return Response([serialize(o) for o in WorkOrder.objects.filter(manufacturer=member.manufacturer).order_by('-id')])
    from .permissions import require_capability
    require_capability(member, 'orders', writing=True)
    values = {key: str(request.data.get(key, '')).strip() for key in ('reference', 'customer', 'product')}
    if not all(values.values()) or len(values['reference']) > 80 or any(len(values[k]) > 200 for k in ('customer', 'product')):
        return Response({'detail': 'Provide a reference (80 characters maximum), customer and product (200 maximum).'}, status=400)
    try:
        workflow_id = int(request.data.get('workflow'))
    except (ValueError, TypeError):
        return Response({'detail': 'Provide a valid workflow ID.'}, status=400)
    workflow = get_object_or_404(Workflow, manufacturer=member.manufacturer, pk=workflow_id)
    if not workflow.stages or not all(isinstance(s, str) and 0 < len(s) <= 100 for s in workflow.stages):
        return Response({'detail': 'Workflow has invalid stages.'}, status=400)
    try:
        with transaction.atomic():
            order = WorkOrder.objects.create(manufacturer=member.manufacturer, stages=workflow.stages, **values)
            OrderEvent.objects.create(order=order, actor=request.user, stage=order.stages[0])
    except IntegrityError:
        return Response({'detail': 'Reference already exists for this manufacturer.'}, status=409)
    return Response(serialize(order), status=201)


@api_view(['POST'])
def advance(request, tenant, pk):
    member = membership(request.user, tenant)
    from .permissions import require_capability
    require_capability(member, 'orders', writing=True)
    with transaction.atomic():
        order = get_object_or_404(WorkOrder, manufacturer=member.manufacturer, pk=pk)
        if hasattr(order, 'commercial_document'):
            return Response({'detail': 'This order is controlled by approved business documents. Complete the relevant workflow documents instead of manually advancing the tracker.'}, status=400)
        if request.data.get('revision') != order.revision:
            return Response({'detail': 'Order changed; refresh before advancing.'}, status=409)
        if order.stage_index + 1 >= len(order.stages):
            return Response({'detail': 'Workflow already complete.'}, status=400)
        previous = order.stages[order.stage_index]
        changed = WorkOrder.objects.filter(pk=order.pk, revision=order.revision).update(
            stage_index=order.stage_index + 1, revision=order.revision + 1)
        if not changed:
            return Response({'detail': 'Order changed; refresh before advancing.'}, status=409)
        order.refresh_from_db()
        OrderEvent.objects.create(order=order, actor=request.user, previous_stage=previous, stage=order.stages[order.stage_index])
    return Response(serialize(order))
