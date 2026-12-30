from core.permissions import require_capability
import json,hashlib,uuid
from decimal import Decimal
from django.db import transaction
from django.db.models import Q,Sum,F
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError,PermissionDenied
from core.business_views import membership
from core.common import page
from core.uploads import stored_private_document
from .models import Job,Material,Operation,Reservation,MaterialEntry,OperationEntry,OutputReport,Attachment
from .serializers import JobInput,ActionInput,MaterialActionInput,OperationLogInput,OutputInput,InspectionInput
from . import services
from core.audit_remarks import audit_remark, require_manual_reason


def output_record(report):
    return {'id':report.pk,'job_id':report.job_id,'parent':report.parent_id,'quantity':str(report.quantity),
        'accepted_quantity':str(report.accepted_quantity),'scrap_quantity':str(report.scrap_quantity),'rework_quantity':str(report.rework_quantity),
        'rework_remaining':str(report.rework_quantity-services.total(report.rework_outputs.exclude(status='cancelled'),'quantity')),
        'lot':report.lot,'location':report.location_id,'location_name':report.location.name,'status':report.status,
        'inspection_notes':report.inspection_notes,'created_at':report.created_at,'inspected_at':report.inspected_at}


def material_record(material):
    totals=services.material_totals(material)
    return {'id':material.pk,'position':material.position,'item':material.item_id,'item_snapshot':material.item_snapshot,
        'net_quantity':str(material.net_quantity),'planned_quantity':str(material.planned_quantity),
        'operation_position':material.operation_position,'supply_route':material.supply_route,'child_bom':material.child_bom_id,
        'child_job_count':material.child_jobs.count(),'child_plannable_quantity':str(max(Decimal('0'),material.planned_quantity-services.production_commitment(material.child_jobs.all()))),
        'minimum_consumption_now':str(services.required_consumption(material.job,material)),**{key:str(value) for key,value in totals.items()}}


def record(job,detail=False):
    totals=services.job_totals(job)
    result={'id':job.pk,'reference':job.reference,'status':job.status,'version':job.version,'title':job.title,
        'package':job.package_id,'package_reference':job.package.reference,'quantity':str(job.quantity),
        'output':job.source_snapshot.get('output',{}),'planned_start':job.planned_start,'due_date':job.due_date,
        'order_line':job.order_line_id,'order_reference':job.order_line.document.reference if job.order_line_id else '',
        'parent_material':job.parent_material_id,'parent_job':job.parent_material.job_id if job.parent_material_id else None,
        'output_location':job.output_location_id,'output_location_name':job.output_location.name,
        **{key:str(value) for key,value in totals.items()}}
    if detail:
        result['pending_output_count']=job.outputs.exclude(status__in=['posted','cancelled']).count()
        result.update(instructions=job.instructions,completion_notes=job.completion_notes,unproduced_quantity=str(job.unproduced_quantity),source_snapshot=job.source_snapshot)
        result['materials']=[material_record(material) for material in job.materials.all()]
        result['operations']=[]
        previous_good=job.quantity
        for operation in job.operations.select_related('assignee__user'):
            op_totals=services.operation_totals(operation)
            result['operations'].append({'id':operation.pk,'position':operation.position,'name':operation.name,'instructions':operation.instructions,
                'assignee':operation.assignee_id,'assignee_name':operation.assignee.user.username if operation.assignee_id else '',
                'available_to_process':str(max(Decimal('0'),previous_good-op_totals['processed'])),
                **{key:str(value) for key,value in op_totals.items()}})
            previous_good=op_totals['good']
        result['attachments']=list(job.attachments.order_by('id').values('id','original_name','size','created_at'))
    return result


class TenantAPI(GenericAPIView):
    def tenant(self,writing=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'production', writing=writing)
        if writing:services.stock.lock_tenant(member.manufacturer)
        return member.manufacturer
    def job(self,locked=False):
        tenant=self.tenant(writing=locked)
        return get_object_or_404(Job.objects.select_for_update() if locked else Job.objects.all(),manufacturer=tenant,pk=self.kwargs['pk'])
    def stale(self,job,values):
        version=values.get('version')
        if type(version) is not int or version!=job.version:return Response({'detail':'This job changed. Reload before continuing.'},status=409)
    def body(self):return {key:value for key,value in self.request.data.items() if key not in ['version','client_request_id']}
    def replay(self,model,job,values,identity):
        key=serializers.UUIDField().run_validation(self.request.data.get('client_request_id',str(uuid.uuid4())))
        digest=hashlib.sha256(json.dumps({'job':job.pk,'identity':identity,'values':values},sort_keys=True,default=str).encode()).hexdigest()
        previous=model.objects.filter(manufacturer=job.manufacturer,client_request_id=key).first()
        if previous and previous.request_hash!=digest:raise ValidationError({'client_request_id':'This request ID was already used for different production content.'})
        return key,digest,previous


class JobsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant();qs=Job.objects.filter(manufacturer=tenant).select_related('package','output_location','order_line__document','parent_material').order_by('-id')
        for field in ['status','package','parent_material','order_line']:
            value=request.GET.get(field)
            if value:
                if field!='status' and not value.isdigit():raise ValidationError({field:'Choose a valid ID.'})
                qs=qs.filter(**{field:value})
        query=request.GET.get('search','').strip()
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(title__icontains=query)|Q(output_item__code__icontains=query)|Q(order_line__document__reference__icontains=query))
        return page(request,qs,record)
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant=self.tenant(writing=True);values=dict(request.data)
        key=serializers.UUIDField().run_validation(values.pop('client_request_id',str(uuid.uuid4())))
        digest=hashlib.sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()
        previous=Job.objects.filter(manufacturer=tenant,client_request_id=key).first()
        if previous:
            if previous.request_hash!=digest:return Response({'detail':'Request ID was already used for different job content.'},status=409)
            return Response(record(previous,True))
        data=JobInput(data=values,context={'tenant':tenant});data.is_valid(raise_exception=True)
        return Response(record(services.create(tenant,request.user,dict(data.validated_data),key,digest),True),status=201)


class PlanningAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant=self.tenant()
        qs=services.Package.objects.filter(manufacturer=tenant,status='released').select_related('output_item','order_line__document').order_by('-id')
        package_id=request.GET.get('package')
        if package_id:
            if not package_id.isdigit():raise ValidationError({'package':'Choose a valid BOM ID.'})
            qs=qs.filter(pk=package_id)
        query=request.GET.get('search','')
        if query:qs=qs.filter(Q(reference__icontains=query)|Q(title__icontains=query)|Q(output_item__code__icontains=query)|Q(order_line__document__reference__icontains=query))
        def option(package):
            available=services.order_available(package.order_line) if package.order_line_id else None
            return {'id':package.pk,'text':f'{package.reference} Â· {package.title} Â· {package.variant} Â· R{package.revision}',
                'kind':package.kind,'output':package.output_snapshot,'title':package.title,'output_quantity':str(package.output_quantity),
                'available_to_plan':str(max(Decimal('0'),available)) if available is not None else None}
        return page(request,qs,option)


class JobAPI(TenantAPI):
    def get(self,request,*args,**kwargs):return Response(record(self.job(),True))
    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        job=self.job(locked=True);stale=self.stale(job,request.data)
        if stale is not None:return stale
        if job.status!='draft':raise ValidationError({'status':'Only draft plans may be edited. Released material/output facts cannot be rewritten.'})
        data=JobInput(job,data=self.body(),context={'tenant':job.manufacturer});data.is_valid(raise_exception=True)
        values=dict(data.validated_data);operations=values.pop('operations',None);steps=values.pop('material_steps',None)
        for key,value in values.items():setattr(job,key,value)
        services.validate_capacity(job);job.save();services.scale_materials(job)
        if operations is not None:services.save_operations(job,operations,steps)
        elif steps is not None:
            operations=[{'name':op.name,'instructions':op.instructions,'assignee':op.assignee} for op in job.operations.all()]
            services.save_operations(job,operations,steps)
        services.changed(job,request.user,'plan_edited')
        return Response(record(job,True))


class ActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);stale=self.stale(job,request.data)
        if stale is not None:return stale
        data=ActionInput(data=self.body());data.is_valid(raise_exception=True)
        return Response(record(services.transition(job,request.user,data.validated_data['action'],data.validated_data['reason']),True))


class MaterialAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);material=get_object_or_404(Material,manufacturer=job.manufacturer,job=job,pk=kwargs['material'])
        key,digest,previous=self.replay(MaterialEntry,job,self.body(),material.pk)
        if previous:return Response(record(job,True))
        stale=self.stale(job,request.data)
        if stale is not None:return stale
        data=MaterialActionInput(data=self.body(),context={'tenant':job.manufacturer});data.is_valid(raise_exception=True)
        services.material_action(job,material,request.user,dict(data.validated_data),key,digest)
        return Response(record(job,True))


class ReservationsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        job=self.job();material=get_object_or_404(Material,manufacturer=job.manufacturer,job=job,pk=kwargs['material'])
        qs=material.reservations.filter(remaining__gt=0).select_related('balance__location').order_by('id')
        return page(request,qs,lambda reservation:{'id':reservation.pk,'remaining':str(reservation.remaining),'balance':reservation.balance_id,
            'lot':reservation.balance.lot,'location':reservation.balance.location.code,
            'text':f'{reservation.balance.location.code} Â· {reservation.balance.lot or "Untracked"} Â· {reservation.remaining} reserved'})


class MaterialEntriesAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        job=self.job();qs=job.material_entries.select_related('material','location','actor').order_by('-id')
        material=request.GET.get('material')
        if material:
            if not material.isdigit():raise ValidationError({'material':'Choose a valid material ID.'})
            qs=qs.filter(material_id=material)
        if request.GET.get('kind'):qs=qs.filter(kind=request.GET['kind'])
        return page(request,qs,lambda entry:{'id':entry.pk,'material':entry.material_id,'item':entry.material.item_snapshot,'kind':entry.kind,
            'quantity':str(entry.quantity),'issue_remaining':str(services.issue_remaining(entry)) if entry.kind=='issue' else None,
            'lot':entry.lot,'location':entry.location.code if entry.location_id else '','location_id':entry.location_id,
            'reservation':entry.reservation_id,'source_issue':entry.source_issue_id,'variance_authorized':entry.variance_authorized,
            'actor':entry.actor.username,'reason':entry.reason,'created_at':entry.created_at})


class OperationEntriesAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        job=self.job();qs=job.operation_entries.select_related('operation','actor').order_by('-id')
        return page(request,qs,lambda entry:{'id':entry.pk,'operation':entry.operation_id,'operation_name':entry.operation.name,
            'kind':entry.kind,'source_output':entry.source_output_id,'quantity':str(entry.quantity),'good_quantity':str(entry.good_quantity),
            'scrap_quantity':str(entry.quantity-entry.good_quantity),'minutes':str(entry.minutes),'operator_name':entry.operator_name,
            'actor':entry.actor.username,'notes':entry.notes,'created_at':entry.created_at})
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);operation=get_object_or_404(Operation,manufacturer=job.manufacturer,job=job,pk=kwargs['operation'])
        key,digest,previous=self.replay(OperationEntry,job,self.body(),operation.pk)
        if previous:return Response(record(job,True))
        stale=self.stale(job,request.data)
        if stale is not None:return stale
        data=OperationLogInput(data=self.body(),context={'tenant':job.manufacturer});data.is_valid(raise_exception=True)
        services.log_operation(job,operation,request.user,dict(data.validated_data),key,digest)
        return Response(record(job,True))


class AssignmentAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);stale=self.stale(job,request.data)
        if stale is not None:return stale
        if job.status in ['completed','closed','cancelled']:raise ValidationError({'status':'This job no longer accepts assignment changes.'})
        operation=get_object_or_404(Operation,manufacturer=job.manufacturer,job=job,pk=kwargs['operation'])
        from core.models import Membership
        assignee=request.data.get('assignee')
        member=get_object_or_404(Membership,manufacturer=job.manufacturer,active=True,user__is_active=True,pk=assignee) if assignee else None
        reason=audit_remark(serializers.CharField(max_length=1000,allow_blank=True).run_validation(request.data.get('reason','')))
        operation.assignee=member;operation.save();services.changed(job,request.user,'operation_assigned',reason)
        return Response(record(job,True))


class OutputsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        job=self.job();qs=job.outputs.select_related('location').order_by('-id')
        if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
        if request.GET.get('rework')=='open':
            qs=qs.annotate(committed=Sum('rework_outputs__quantity',filter=~Q(rework_outputs__status='cancelled'),default=0)).filter(status='posted',rework_quantity__gt=F('committed'))
        return page(request,qs,output_record)
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);key,digest,previous=self.replay(OutputReport,job,self.body(),'output')
        if previous:return Response({**record(job,True),'changed_output':output_record(previous)})
        stale=self.stale(job,request.data)
        if stale is not None:return stale
        data=OutputInput(data=self.body(),context={'tenant':job.manufacturer});data.is_valid(raise_exception=True)
        report=services.create_output(job,request.user,dict(data.validated_data),key,digest)
        return Response({**record(job,True),'changed_output':output_record(report)},status=201)


class OutputActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True);report=get_object_or_404(OutputReport,manufacturer=job.manufacturer,job=job,pk=kwargs['output'])
        if request.data.get('action')=='post' and report.status=='posted':return Response(record(job,True))
        stale=self.stale(job,request.data)
        if stale is not None:return stale
        action=request.data.get('action');values=self.body();values.pop('action',None)
        if action=='inspect':
            data=InspectionInput(data=values);data.is_valid(raise_exception=True)
            services.inspect_output(job,report,request.user,dict(data.validated_data))
        else:
            reason=serializers.CharField(max_length=4000).run_validation(values.get('reason',''))
            if set(values)-{'reason'}:raise ValidationError({'detail':'Provide action, version and reason only.'})
            if action=='post':services.post_output(job,report,request.user,reason)
            elif action=='cancel' and report.status in ['pending','inspected']:
                report.status='cancelled';report.save();services.changed(job,request.user,'output_cancelled',reason)
            else:raise ValidationError({'action':'Inspect, post or cancel an unposted report.'})
        return Response({**record(job,True),'changed_output':output_record(report)})


class HistoryAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        job=self.job()
        return page(request,job.events.select_related('actor').order_by('-id'),lambda event:{'id':event.pk,'action':event.action,'reason':event.reason,
            'actor':event.actor.username,'snapshot':event.snapshot,'created_at':event.created_at})


class AttachmentAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        job=self.job(locked=True)
        if job.status=='cancelled':raise ValidationError({'status':'Cancelled jobs do not accept new evidence.'})
        if job.attachments.count()>=20:raise ValidationError({'file':'At most 20 evidence files per job.'})
        attachment=Attachment.objects.create(manufacturer=job.manufacturer,job=job,uploaded_by=request.user,**stored_private_document(request.FILES.get('file'),'production_documents'))
        services.changed(job,request.user,'attachment_added',attachment.original_name)
        return Response(record(job,True),status=201)
    def get(self,request,*args,**kwargs):
        job=self.job();attachment=get_object_or_404(Attachment,manufacturer=job.manufacturer,job=job,pk=kwargs['attachment'])
        response=FileResponse(attachment.file.open('rb'),as_attachment=True,filename=attachment.original_name,content_type=attachment.content_type)
        response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff';return response
