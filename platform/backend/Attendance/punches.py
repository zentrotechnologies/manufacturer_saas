import hashlib
import json
import uuid
from django.db import connection,transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError,APIException
from People.attendance_validation import validate_fix
from .models import Workplace,Punch
from django.utils import timezone

def approved_correction(punch):
    if not punch:return None
    from People.models import AttendanceCorrection
    return AttendanceCorrection.objects.filter(manufacturer_id=punch.manufacturer_id,employee_id=punch.employee_id,arrival_punch_id=punch.pk,status='approved').first()

from .services import record as workplace_record


class PunchConflict(APIException):
    status_code=409
    default_detail='Attendance state changed. Refresh before trying again.'


def record(punch):
    site={key:value for key,value in punch.workplace_snapshot.items() if key not in ['latitude','longitude']}
    return {'id':punch.pk,'kind':punch.kind,'session':str(punch.session),'client_request_id':str(punch.client_request_id),
            'employee':punch.employee_id,'employee_name':punch.employee.user.get_full_name() or punch.employee.user.username,
            'workplace':site,'latitude':str(punch.latitude),'longitude':str(punch.longitude),
            'accuracy_metres':str(punch.accuracy_metres),'distance_metres':str(punch.distance_metres),
            'captured_at':punch.captured_at.isoformat(),'received_at':punch.received_at.isoformat()}


@transaction.atomic
def submit(member,values):
    values=dict(values)
    fingerprint=hashlib.sha256(json.dumps(values,default=str,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('attendance:'||%s::text,0))",[member.pk])
    existing=Punch.objects.filter(employee=member,client_request_id=values['client_request_id']).first()
    if existing:
        if existing.request_hash!=fingerprint:raise PunchConflict('This request identifier was already used for different attendance evidence.')
        return existing,False
    previous=Punch.objects.filter(employee=member).order_by('-id').first()
    if values['kind']=='in':
        if previous and previous.kind=='in' and not approved_correction(previous):raise PunchConflict('An attendance session is already open. Clock out before starting another.')
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('attendance-site:'||%s::text,0))",[values['workplace']])
        site=get_object_or_404(Workplace,pk=values['workplace'],manufacturer=member.manufacturer,active=True)
        snapshot=workplace_record(site);session=uuid.uuid4()
    else:
        if not previous or previous.kind!='in' or approved_correction(previous):raise PunchConflict('No open attendance session is available to clock out.')
        if values['workplace']!=previous.workplace_id:raise ValidationError({'workplace':'Clock out against the workplace captured at clock-in.'})
        snapshot=previous.workplace_snapshot;session=previous.session
    fix=validate_fix({key:str(values[key]) for key in ['latitude','longitude','accuracy_metres','captured_at']},snapshot)
    punch=Punch.objects.create(manufacturer=member.manufacturer,employee=member,workplace_id=values['workplace'],
        kind=values['kind'],session=session,client_request_id=values['client_request_id'],request_hash=fingerprint,
        workplace_snapshot=snapshot,latitude=values['latitude'],longitude=values['longitude'],accuracy_metres=values['accuracy_metres'],
        distance_metres=fix['distance_metres'],captured_at=fix['captured_at'])
    punch.refresh_from_db()
    return punch,True
