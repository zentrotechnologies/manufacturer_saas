from datetime import date
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException,PermissionDenied,ValidationError
from .models import Book,FinancialYear,Account,ConfigurationEvent
from core.audit_remarks import audit_remark, require_manual_reason

MODELS={'books':Book,'years':FinancialYear,'accounts':Account}
EVENT_FIELDS={'books':'book','years':'financial_year','accounts':'account'}
IMMUTABLE={'books':['code','currency'],'years':['book_id','starts_on','ends_on'],'accounts':['book_id','code','account_type']}


class StaleConfiguration(APIException):
    status_code=409
    default_detail='This accounting configuration changed. Refresh before saving.'


def record(instance):
    result={}
    for field in instance._meta.concrete_fields:
        if field.name=='manufacturer':continue
        value=getattr(instance,field.attname)
        result[field.attname]=value.isoformat() if isinstance(value,date) else value
    return result


@transaction.atomic
def save_configuration(member,kind,values,pk=None):
    if member.role!='admin':raise PermissionDenied('Manufacturer Admin required for accounting setup.')
    values=dict(values);reason=values.pop('reason');version=values.pop('version',None)
    model=MODELS[kind]
    # Lock a book before its children so deactivation cannot race child creation.
    if kind!='books':
        book=get_object_or_404(Book.objects.select_for_update(),pk=values['book_id'],manufacturer=member.manufacturer)
        if not book.active:raise ValidationError({'book_id':'Reactivate this book before changing its configuration.'})
    if pk is None:
        if version is not None:raise ValidationError({'version':'A new record has no previous version.'})
        instance=model(manufacturer=member.manufacturer)
    else:
        instance=get_object_or_404(model.objects.select_for_update(),pk=pk,manufacturer=member.manufacturer)
        if version is None or version!=instance.version:raise StaleConfiguration()
        for field in IMMUTABLE[kind]:
            if getattr(instance,field)!=values[field]:raise ValidationError({field:'This identity is permanent. Deactivate the record and create a corrected one.'})
        if instance.active and not values["active"]:require_manual_reason(reason,"deactivate this accounting record")
        if kind=="years" and not instance.closed and values["closed"]:require_manual_reason(reason,"close this financial year")
        instance.version+=1
    for key,value in values.items():setattr(instance,key,value)
    instance.save();instance.refresh_from_db()
    ConfigurationEvent.objects.create(manufacturer=member.manufacturer,actor=member.user,version=instance.version,reason=audit_remark(reason),snapshot=record(instance),**{EVENT_FIELDS[kind]:instance})
    return instance
