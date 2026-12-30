from core.permissions import require_capability
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from core.business_views import membership
from core.common import page
from core.uploads import stored_private_document
from .models import Document, Attachment
from .serializers import DocumentInput, present_line_route
from PlatformAccess.serializers import StrictInput
from . import services


def record(document, detail=False):
    result = {'id':document.pk,'kind':document.kind,'reference':document.reference,'status':document.status,
        'version':document.version,'revision_number':document.revision_number,'customer_name':document.customer_name,
        'subject':document.subject,'document_date':document.document_date,'currency':document.currency,
        'total_amount':str(document.total_amount),'source_id':document.source_id,'tracking_order_id':document.tracking_order_id}
    result['deleted']=getattr(document,'deletion_state',None)=='delete'
    if detail:
        result['deleted']=services.deleted(document)
        result['can_delete']=services.draft_delete_allowed(document)
        result['can_restore']=result['deleted'] and document.kind=='enquiry' and document.status=='cancelled'
        result.update(DocumentInput(document).data)
        result.update(subtotal=str(document.subtotal),discount_amount=str(document.discount_amount),tax_amount=str(document.tax_amount))
        result['items'] = list(document.items.values('id','position','aircare_details','item_id','fulfilment_route','description','specifications','hsn_code','unit','quantity','unit_price','supply','installation','discount_percent','tax_percent','base_amount','discount_amount','tax_amount','total_amount'))
        result['items'] = [{**line, 'item':line['item_id']} for line in result['items']]
        for line in result['items']:
            if not line['aircare_details'] or document.manufacturer.slug != 'aircare':
                line.pop('aircare_details')
            else:
                present_line_route(line)
        result['history'] = list(document.events.select_related('actor').values('action','previous_status','status','reason','created_at','actor__username','snapshot'))
        result['attachments'] = list(document.attachments.values('id','original_name','size','created_at'))
        result['related'] = list(document.conversions.values('id','kind','reference','status'))
        result['source_reference'] = document.source.reference if document.source_id else ''
        result['revision_of_reference'] = document.revision_of.reference if document.revision_of_id else ''
    return result


class TenantAPI(GenericAPIView):
    def tenant(self, writing=False):
        member = membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'commercial', writing=writing)
        return member.manufacturer

    def document(self, locked=False):
        tenant = self.tenant(writing=locked)
        qs = Document.objects.select_for_update() if locked else Document.objects.all()
        return get_object_or_404(qs,manufacturer=tenant,pk=self.kwargs['pk'])


class DocumentsAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        tenant = self.tenant()
        qs = Document.objects.filter(manufacturer=tenant).order_by('-id')
        kind,status,query = request.GET.get('kind'),request.GET.get('status'),request.GET.get('search','').strip()
        qs=services.document_register(qs,deleted_only=status=='deleted')
        if kind: qs=qs.filter(kind=kind)
        if status and status!='deleted': qs=qs.filter(status=status)
        register = tenant.slug == 'aircare' and kind == 'enquiry'
        if register:
            from .aircare import register_queryset, register_values
            qs = register_queryset(qs, request.GET, query)
        elif query: qs=qs.filter(Q(reference__icontains=query)|Q(customer_name__icontains=query)|Q(subject__icontains=query))
        response = page(request, qs, (lambda doc: {**record(doc), **register_values(doc)}) if register else record)
        if tenant.slug == 'aircare':
            from .aircare import ENQUIRY_CHOICES, REGISTER, EXTRA_FIELDS
            response.data.update(register_columns=REGISTER, enquiry_fields=EXTRA_FIELDS)
            response.data['enquiry_choices'] = ENQUIRY_CHOICES
            from .offer_defaults import OFFER_DEFAULTS
            response.data['offer_defaults'] = OFFER_DEFAULTS
        return response

    @transaction.atomic
    def post(self,request,*args,**kwargs):
        tenant = self.tenant(writing=True)
        # Downstream documents must be converted from their approved source.
        if request.data.get('kind') != 'enquiry':
            raise ValidationError({'kind':'Start with an enquiry. Convert qualified enquiries into quotations and accepted quotations into orders.'})
        data = DocumentInput(data=request.data,context={'tenant':tenant})
        data.is_valid(raise_exception=True)
        document = services.create(tenant,request.user,'enquiry',dict(data.validated_data))
        return Response(record(document,True),status=201)


class DocumentAPI(TenantAPI):
    def get(self,request,*args,**kwargs):
        return Response(record(self.document(),True))

    @transaction.atomic
    def patch(self,request,*args,**kwargs):
        document = self.document(locked=True)
        if request.data.get('version') != document.version:
            return Response({'detail':'This document changed. Reload before saving.'},status=409)
        if document.status != 'draft':
            raise ValidationError({'status':'Only draft documents can be edited. Use revision/reopen actions when available.'})
        values = {key:value for key,value in request.data.items() if key != 'version'}
        unknown = set(values) - set(DocumentInput.Meta.fields)
        if unknown: raise ValidationError({'detail':'Cannot edit these fields: '+', '.join(sorted(unknown))})
        data = DocumentInput(document,data=values,context={'tenant':document.manufacturer})
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data); items=changes.pop('items')
        for name,value in changes.items(): setattr(document,name,value)
        document.version+=1
        services.save_lines(document,items)
        services.event(document,request.user,'edited',document.status)
        return Response(record(document,True))


    @transaction.atomic
    def delete(self,request,*args,**kwargs):
        document=self.document(locked=True)
        data=DeleteInput(data=request.data);data.is_valid(raise_exception=True)
        if data.validated_data['version']!=document.version:
            return Response({'detail':'Document changed. Reload before deleting.'},status=409)
        services.remove_enquiry(document,request.user,data.validated_data['reason'])
        return Response({'detail':'Enquiry deleted from the active register. History and attachments are retained; restore it from the Deleted filter.','reference':document.reference})


class DeleteInput(StrictInput):
    version=serializers.IntegerField(min_value=0)
    reason=serializers.CharField(min_length=10,max_length=2000)



class ActionInput(serializers.Serializer):
    version = serializers.IntegerField(min_value=0)
    action = serializers.ChoiceField(choices=['submit','qualify','approve','reject','issue','accept','decline','confirm','cancel','reopen','convert','revise','withdraw','restore'])
    reason = serializers.CharField(max_length=2000,required=False,allow_blank=True)


class DocumentActionAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        document=self.document(locked=True)
        data=ActionInput(data=request.data); data.is_valid(raise_exception=True)
        if data.validated_data['version']!=document.version:
            return Response({'detail':'Document changed. Reload before continuing.'},status=409)
        action=data.validated_data['action']
        if action=='restore':
            document=services.restore_enquiry(document,request.user,data.validated_data.get('reason',''))
        elif action in ['convert','revise']:
            document=services.convert(document,request.user,revision=action=='revise')
        else:
            document=services.transition(document,request.user,action,data.validated_data.get('reason',''))
        return Response(record(document,True))


class AttachmentAPI(TenantAPI):
    @transaction.atomic
    def post(self,request,*args,**kwargs):
        document=self.document(locked=True)
        if document.status in ['cancelled','superseded']: raise ValidationError({'file':'Attachments cannot be added to cancelled or superseded documents.'})
        upload=request.FILES.get('file')
        if not upload or upload.size>10*1024*1024: raise ValidationError({'file':'Choose a PDF, PNG or JPEG file up to 10 MB.'})
        if document.attachments.count()>=20: raise ValidationError({'file':'At most 20 attachments are allowed per document.'})
        attachment=Attachment.objects.create(manufacturer=document.manufacturer,document=document,
            uploaded_by=request.user,**stored_private_document(upload,'commercial_attachments'))
        document.version+=1; document.save()
        services.event(document,request.user,'attachment_added',document.status,attachment.original_name)
        return Response(record(document,True),status=201)

    def get(self,request,*args,**kwargs):
        document=self.document()
        attachment=get_object_or_404(Attachment,document=document,manufacturer=document.manufacturer,pk=kwargs['attachment'])
        response=FileResponse(attachment.file.open('rb'),as_attachment=True,filename=attachment.original_name,content_type=attachment.content_type)
        response['X-Content-Type-Options']='nosniff'; response['Cache-Control']='private, no-store'
        return response


class QuotationPDFAPI(TenantAPI):
    def get(self, request, *args, **kwargs):
        document = self.document()
        if document.kind != 'quotation' or document.manufacturer.slug != 'aircare':
            from django.http import Http404
            raise Http404
        from .offer_pdf import render_offer
        company = document.manufacturer
        logo = None
        if company.logo:
            try:
                with company.logo.open('rb') as stream:
                    logo = stream.read()
            except (OSError, ValueError):
                pass
        branding = {key: getattr(company, key) for key in
                    ['name', 'legal_name', 'address', 'gstin', 'contact_phone', 'contact_email']}
        snapshot = record(document, detail=True)
        response = FileResponse(render_offer(snapshot, branding, logo), content_type='application/pdf',
                                as_attachment=request.GET.get('download') == '1',
                                filename=document.reference.replace('/', '-') + '.pdf')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
