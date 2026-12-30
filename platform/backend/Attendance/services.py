from django.db import transaction,connection
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError,APIException
from .models import Workplace,WorkplaceEvent
from core.audit_remarks import audit_remark, require_manual_reason


class StaleWorkplace(APIException):
    status_code=409
    default_detail='This workplace changed. Refresh it before saving.'


def record(site,private=True):
    values={'id':site.pk,'name':site.name,'address':site.address,'active':site.active,
            'version':site.version,'radius_metres':str(site.radius_metres),'maximum_accuracy_metres':str(site.maximum_accuracy_metres)}
    if private:values.update(latitude=str(site.latitude),longitude=str(site.longitude))
    return values


@transaction.atomic
def save_workplace(member,values,pk=None):
    values=dict(values);reason=values.pop('reason');version=values.pop('version',None)
    if pk is None:
        if version is not None:raise ValidationError({'version':'New workplaces do not have a previous version.'})
        site=Workplace(manufacturer=member.manufacturer)
    else:
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('attendance-site:'||%s::text,0))",[pk])
        site=get_object_or_404(Workplace.objects.select_for_update(),pk=pk,manufacturer=member.manufacturer)
        if version is None or version!=site.version:raise StaleWorkplace()
        if site.active and not values["active"]:require_manual_reason(reason,"deactivate this workplace")
        site.version+=1
    for key,value in values.items():setattr(site,key,value)
    site.save();site.refresh_from_db()
    WorkplaceEvent.objects.create(manufacturer=member.manufacturer,workplace=site,actor=member.user,version=site.version,reason=audit_remark(reason),snapshot=record(site))
    return site
