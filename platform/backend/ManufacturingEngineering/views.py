from core.permissions import require_capability
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from core.business_views import membership
from core.common import page
from core.uploads import stored_private_document
from Commercial.models import Line as SalesLine
from .models import Package, Drawing
from .serializers import PackageInput, ActionInput, DrawingInput
from . import services


def record(package,detail=False):
    result={'id':package.pk,'reference':package.reference,'revision':package.revision,'version':package.version,
        'kind':package.kind,'status':package.status,'title':package.title,'variant':package.variant,
        'output_item':package.output_item_id,'output_snapshot':package.output_snapshot,
        'order_line':package.order_line_id,'template':package.template_id,'created_at':package.created_at,
        'output_quantity':str(package.output_quantity)}
    if package.order_line_id:
        line=package.order_line
        result.update(order_reference=line.document.reference,customer_name=line.document.customer_name,
            ordered_quantity=str(line.quantity),order_description=line.description,order_id=line.document_id)
    if detail:
        result.update(services.snapshot(package))
        result.update(output_item=package.output_item_id,order_line=package.order_line_id,template=package.template_id,
            revision_of=package.revision_of_id)
        result['lines']=[{'id':line.pk,'item':line.item_id,'item_snapshot':line.item_snapshot,
            'quantity':str(line.quantity),'scrap_percent':str(line.scrap_percent),'supply_route':line.supply_route,
            'child_bom':line.child_bom_id,'child_reference':line.child_bom.reference if line.child_bom_id else '',
            'operation':line.operation,'notes':line.notes} for line in package.lines.select_related('child_bom')]
        result['drawings']=list(package.drawings.order_by('id').values('id','kind','drawing_number','drawing_revision','title','original_name','size','withdrawn','withdrawal_reason','created_at'))
        result['revisions']=list(Package.objects.filter(manufacturer=package.manufacturer,family=package.family).order_by('revision').values('id','reference','revision','status'))
    return result


class TenantAPI(GenericAPIView):
    def tenant(self,writing=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'engineering', writing=writing)
        if writing: services.lock_tenant(member.manufacturer)
        return member.manufacturer

    def package(self,locked=False):
        tenant=self.tenant(writing=locked)
        qs=Package.objects.select_for_update() if locked else Package.objects.all()
        return get_object_or_404(qs,manufacturer=tenant,pk=self.kwargs['pk'])

    def current(self,package,version):
        if type(version) is not int or version!=package.version:
            return Response({'detail':'This package changed. Reload before continuing.'},status=409)


class PackagesAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant()
        qs=Package.objects.filter(manufacturer=tenant).select_related('order_line__document').order_by('-id')
        for field in ['kind','status','output_item','order_line']:
            value=request.GET.get(field)
            if value:
                if field in ['output_item','order_line'] and not value.isdigit(): raise ValidationError({field:'Choose a valid ID.'})
                qs=qs.filter(**{field:value})
        query=request.GET.get('search','').strip()
        if query: qs=qs.filter(Q(reference__icontains=query)|Q(title__icontains=query)|Q(output_item__code__icontains=query)|Q(order_line__document__reference__icontains=query))
        return page(request,qs,record)

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True)
        data=PackageInput(data=request.data,context={'tenant':tenant});data.is_valid(raise_exception=True)
        package=services.create(tenant,request.user,dict(data.validated_data))
        return Response(record(package,True),status=201)


class PackageAPI(TenantAPI):
    def get(self,request,*args,**kwargs): return Response(record(self.package(),True))

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        package=self.package(locked=True)
        stale=self.current(package,request.data.get('version'))
        if stale is not None: return stale
        if package.status!='draft': raise ValidationError({'status':'Only drafts can be edited. Withdraw for correction or create a revision.'})
        values={k:v for k,v in request.data.items() if k!='version'}
        data=PackageInput(package,data=values,context={'tenant':package.manufacturer});data.is_valid(raise_exception=True)
        values=dict(data.validated_data);lines=values.pop('lines',[])
        for key,value in values.items(): setattr(package,key,value)
        package.output_snapshot=services.item_snapshot(package.output_item)
        package.version+=1;package.save();services.save_lines(package,lines);services.audit(package,request.user,'edited',package.status)
        return Response(record(package,True))


class ActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        package=self.package(locked=True)
        data=ActionInput(data=request.data);data.is_valid(raise_exception=True)
        stale=self.current(package,data.validated_data['version'])
        if stale is not None: return stale
        result=services.transition(package,request.user,data.validated_data['action'],data.validated_data.get('reason',''))
        return Response(record(result,True))


class DrawingsAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        package=self.package(locked=True)
        data=DrawingInput(data=request.data);data.is_valid(raise_exception=True)
        stale=self.current(package,data.validated_data['version'])
        if stale is not None: return stale
        kind=data.validated_data['kind']
        if not (package.status=='draft' and kind=='drawing' or package.status=='approved' and kind=='evidence' and package.customer_approval_required):
            raise ValidationError({'status':'Drawings can be uploaded to drafts. Customer approval evidence can be uploaded after internal approval.'})
        if package.drawings.count()>=40: raise ValidationError({'file':'At most 40 retained files are allowed per package. Create a revision if necessary.'})
        values=dict(data.validated_data);values.pop('version')
        if Drawing.objects.filter(package=package,kind=kind,drawing_number=values['drawing_number'],drawing_revision=values['drawing_revision']).exists():
            raise ValidationError({'drawing_number':'This drawing/evidence number and revision already exists, including withdrawn files.'})
        contents=stored_private_document(request.FILES.get('file'),'engineering_documents')
        drawing=Drawing.objects.create(manufacturer=package.manufacturer,package=package,uploaded_by=request.user,**values,**contents)
        package.version+=1;package.save();services.audit(package,request.user,'file_uploaded',package.status,drawing.original_name)
        return Response(record(package,True),status=201)

    def get(self,request,*args,**kwargs):
        package=self.package()
        drawing=get_object_or_404(Drawing,manufacturer=package.manufacturer,package=package,pk=kwargs['drawing'])
        response=FileResponse(drawing.file.open('rb'),as_attachment=True,filename=drawing.original_name,content_type=drawing.content_type)
        response['X-Content-Type-Options']='nosniff';response['Cache-Control']='private, no-store'
        return response


class WithdrawDrawingAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        package=self.package(locked=True)
        stale=self.current(package,request.data.get('version'))
        if stale is not None: return stale
        if package.status!='draft': raise ValidationError({'status':'Withdraw files only while correcting a draft.'})
        reason=serializers.CharField(max_length=1000).run_validation(request.data.get('reason',''))
        drawing=get_object_or_404(Drawing,manufacturer=package.manufacturer,package=package,pk=kwargs['drawing'],withdrawn=False)
        drawing.withdrawn=True;drawing.withdrawal_reason=reason;drawing.save()
        package.version+=1;package.save();services.audit(package,request.user,'file_withdrawn',package.status,reason)
        return Response(record(package,True))


class HistoryAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        package=self.package()
        return page(request,package.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'status':event.status,
            'actor':event.actor.username,'reason':event.reason,'created_at':event.created_at,'snapshot':event.snapshot})


class PlanAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        package=self.package();result=services.material_plan(package)
        # Every table, including an exploded multi-level plan, is paginated.
        response=page(request,result['rows'],lambda row:row)
        response.data.update(output_quantity=result['output_quantity'],note=result['note'])
        return response


class OrderLinesAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant()
        qs=SalesLine.objects.filter(manufacturer=tenant,document__kind='sales_order',document__status='confirmed',fulfilment_route='manufactured').select_related('document').order_by('-document_id','position')
        query=request.GET.get('search','')
        if query: qs=qs.filter(Q(document__reference__icontains=query)|Q(description__icontains=query)|Q(document__customer_name__icontains=query))
        return page(request,qs,lambda line:{'id':line.pk,'text':f'{line.document.reference} Â· {line.description} Â· {line.quantity} {line.unit}',
            'quantity':str(line.quantity),'unit':line.unit,'customer':line.document.customer_name,'order_id':line.document_id})
