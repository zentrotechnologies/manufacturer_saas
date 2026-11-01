"""Recorded intervals, deliberately independent of payable-hours policy."""
from datetime import date,timedelta
from django.db.models import OuterRef,Subquery
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from .models import Punch


def attendance_rows(member,request):
    scope=request.GET.get('scope','mine')
    if scope not in ['mine','all']:raise ValidationError({'scope':'Choose mine or all.'})
    if scope=='all' and member.role!='admin':raise PermissionDenied('Manufacturer Admin required for other employees attendance.')
    try:
        end=date.fromisoformat(request.GET.get('end',str(timezone.localdate())))
        start=date.fromisoformat(request.GET.get('start',str(end-timedelta(days=29))))
    except (ValueError,OverflowError):raise ValidationError({'dates':'Enter valid YYYY-MM-DD dates.'})
    if end<start or (end-start).days>365 or start.year<1900 or end.year>9998:
        raise ValidationError({'dates':'Choose an ordered attendance period of at most 366 days.'})
    rows=Punch.objects.filter(manufacturer=member.manufacturer,received_at__date__gte=start,received_at__date__lte=end).select_related('employee__user').order_by('-id')
    return rows.filter(employee=member) if scope=='mine' else rows


def sessions(rows):
    departures=Punch.objects.filter(session=OuterRef('session'),employee_id=OuterRef('employee_id'),manufacturer_id=OuterRef('manufacturer_id'),kind='out')
    return rows.filter(kind='in').annotate(
        departure_id=Subquery(departures.values('id')[:1]),
        departure_at=Subquery(departures.values('received_at')[:1]))


def session_record(arrival):
    from .punches import approved_correction
    correction=approved_correction(arrival)
    original_arrival=arrival.received_at
    effective_arrival=correction.arrival if correction else original_arrival
    end=correction.departure if correction else arrival.departure_at
    valid=end is None or end>=effective_arrival
    elapsed=int((end-effective_arrival).total_seconds()) if end is not None and valid else None
    site={key:value for key,value in arrival.workplace_snapshot.items() if key not in ['latitude','longitude']}
    return {'session':str(arrival.session),'employee':arrival.employee_id,
            'employee_name':arrival.employee.user.get_full_name() or arrival.employee.user.username,
            'workplace':site,'arrival_id':arrival.pk,'departure_id':arrival.departure_id,
            'original_arrival_at':original_arrival.isoformat(),'correction_id':correction.pk if correction else None,'arrival_at':effective_arrival.isoformat(),'departure_at':end.isoformat() if end else None,
            'status':'time_conflict' if not valid else 'closed' if end else 'open',
            'elapsed_seconds':elapsed}
