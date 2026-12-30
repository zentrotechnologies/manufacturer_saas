import hashlib,io,json
from django.db import transaction,connection
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError,APIException,PermissionDenied
from core.uploads import private_document
from core.private_files import save_private_file
from .models import Journal,Evidence,EvidenceWithdrawal
from .serializers import ConfigurationInput
from .services import StaleConfiguration
from .journals import RequestConflict
from core.audit_remarks import audit_remark, require_manual_reason


class EvidenceInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    active=None;version=None
    journal_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    reference=serializers.CharField(min_length=3,max_length=80)
    revision=serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$',max_length=30)
    title=serializers.CharField(min_length=3,max_length=200)
    file=serializers.FileField(max_length=200)
    client_request_id=serializers.UUIDField()

    def validate(self,data):
        data["reason"]=audit_remark(data["reason"])
        return data


class WithdrawalInput(ConfigurationInput):
    active=None;version=None
    journal_version=serializers.IntegerField(min_value=0,max_value=2147483647)
    client_request_id=serializers.UUIDField()


class EvidenceLimit(APIException):
    status_code=409
    default_detail='This journal has 40 retained documents. Review its evidence register before continuing.'


def record(item):
    withdrawn=getattr(item,'withdrawal',None)
    return {'id':item.pk,'journal_id':item.journal_id,'journal_version':item.journal_version,'reference':item.reference,'revision':item.revision,
        'title':item.title,'original_name':item.original_name,'content_type':item.content_type,'size':item.size,'sha256':item.sha256,
        'uploaded_by':item.uploaded_by.get_full_name() or item.uploaded_by.username,'reason':item.reason,'created_at':item.created_at.isoformat(),
        'withdrawn':bool(withdrawn),'withdrawal':{'actor':withdrawn.actor.get_full_name() or withdrawn.actor.username,'reason':withdrawn.reason,
        'created_at':withdrawn.created_at.isoformat(),'journal_version':withdrawn.journal_version} if withdrawn else None}


def rows():return Evidence.objects.select_related('uploaded_by','withdrawal__actor')


def fingerprint(values):return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def lock_request(member,request_id):
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',[f'accounting-evidence:{member.manufacturer_id}:{request_id}'])


def journal(member,pk,version):
    item=get_object_or_404(Journal.objects.select_for_update(),pk=pk,manufacturer=member.manufacturer)
    if item.version!=version:raise StaleConfiguration('This journal changed. Reopen it before changing supporting documents.')
    if item.status!='draft':raise ValidationError({'status':'Supporting documents can currently be added or withdrawn on drafts only.'})
    from .reviews import ensure_editable
    ensure_editable(item)
    return item


@transaction.atomic
def upload(member,pk,values):
    if member.role!='admin':raise PermissionDenied('Manufacturer Admin required for journal evidence.')
    values=dict(values);content=private_document(values.pop('file'));original=content.pop('file')
    original.seek(0);digest=hashlib.sha256(original.read()).hexdigest();original.seek(0)
    content['original_name']=''.join(character for character in content['original_name'] if character.isprintable()).strip() or 'document'
    request_id=values.pop('client_request_id')
    request_hash=fingerprint({'journal_id':pk,**values,**content,'sha256':digest})
    lock_request(member,request_id)
    previous=rows().filter(manufacturer=member.manufacturer,client_request_id=request_id).first()
    if previous:
        if previous.request_hash!=request_hash:raise RequestConflict()
        return previous,False
    item=journal(member,pk,values['journal_version'])
    if item.evidence.count()>=40:raise EvidenceLimit()
    if item.evidence.filter(reference__iexact=values['reference'],revision__iexact=values['revision']).exists():
        raise ValidationError({'reference':'That document reference/revision is already retained, including withdrawn documents.'})
    path=save_private_file(f'accounting_evidence/{member.manufacturer_id}/{item.pk}/{original.name}',original)
    evidence=Evidence.objects.create(manufacturer=member.manufacturer,book_id=item.book_id,journal=item,uploaded_by=member.user,
        file=path,sha256=digest,client_request_id=request_id,request_hash=request_hash,**content,**values)
    evidence.refresh_from_db()
    return evidence,True


@transaction.atomic
def withdraw(member,pk,evidence_id,values):
    if member.role!='admin':raise PermissionDenied('Manufacturer Admin required for journal evidence.')
    values=dict(values);request_id=values.pop('client_request_id');request_hash=fingerprint({'journal_id':pk,'evidence_id':evidence_id,**values})
    lock_request(member,request_id)
    previous=EvidenceWithdrawal.objects.filter(manufacturer=member.manufacturer,client_request_id=request_id).first()
    if previous:
        if previous.request_hash!=request_hash:raise RequestConflict()
        return get_object_or_404(rows(),pk=previous.evidence_id,manufacturer=member.manufacturer),False
    item=journal(member,pk,values['journal_version'])
    document=get_object_or_404(rows(),pk=evidence_id,journal=item,manufacturer=member.manufacturer)
    if getattr(document,'withdrawal',None) is not None:
        raise ValidationError({'evidence':'This document is already withdrawn. Its file and history are retained.'})
    EvidenceWithdrawal.objects.create(manufacturer=member.manufacturer,book_id=item.book_id,journal=item,evidence=document,
        actor=member.user,client_request_id=request_id,request_hash=request_hash,**values)
    return get_object_or_404(rows(),pk=evidence_id),True


def verified_content(document):
    try:
        with document.file.open('rb') as source:contents=source.read(10485761)
    except (OSError,ValueError):
        raise ValidationError({'file':'The retained file is unavailable. Contact your administrator.'})
    if len(contents)!=document.size or hashlib.sha256(contents).hexdigest()!=document.sha256:
        raise ValidationError({'file':'The retained file failed its integrity check. Contact your administrator.'})
    return io.BytesIO(contents)
