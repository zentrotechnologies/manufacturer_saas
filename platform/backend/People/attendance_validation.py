"""GPS evidence validation, independent of shifts, leave and payroll policy.

Coordinates are client evidence, not proof against GPS/device spoofing. Never log
submitted coordinates or raw validation payloads.
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import math

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError


def number(value, field, minimum, maximum):
    if isinstance(value, bool) or value is None:
        raise ValidationError({field:'Enter a finite numeric value.'})
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError({field:'Enter a finite numeric value.'})
    if not parsed.is_finite() or parsed < Decimal(str(minimum)) or parsed > Decimal(str(maximum)):
        raise ValidationError({field:f'Enter a value between {minimum} and {maximum}.'})
    return parsed


def workplace_geometry(latitude, longitude, radius_metres, maximum_accuracy_metres):
    """All values must be explicitly configured; no manufacturer location seeded."""
    latitude = number(latitude,'latitude',-90,90)
    longitude = number(longitude,'longitude',-180,180)
    radius = number(radius_metres,'radius_metres',1,50000)
    accuracy = number(maximum_accuracy_metres,'maximum_accuracy_metres',1,5000)
    if accuracy > radius:
        raise ValidationError({'maximum_accuracy_metres':'Maximum GPS uncertainty cannot exceed the workplace radius.'})
    return {'latitude':str(latitude),'longitude':str(longitude),'radius_metres':str(radius),'maximum_accuracy_metres':str(accuracy)}


def distance_metres(latitude, longitude, centre_latitude, centre_longitude):
    latitude, longitude, centre_latitude, centre_longitude = map(float,(latitude,longitude,centre_latitude,centre_longitude))
    first, second = math.radians(latitude), math.radians(centre_latitude)
    delta_lat, delta_lon = second-first, math.radians(centre_longitude-longitude)
    haversine = math.sin(delta_lat/2)**2 + math.cos(first)*math.cos(second)*math.sin(delta_lon/2)**2
    return 6371008.8 * 2 * math.asin(math.sqrt(max(0,min(1,haversine))))


def validate_fix(payload, geometry, now=None):
    expected = {'latitude','longitude','accuracy_metres','captured_at'}
    if not isinstance(payload,dict) or set(payload) != expected:
        raise ValidationError({'location':'Provide latitude, longitude, accuracy_metres and captured_at only.'})
    latitude = number(payload['latitude'],'latitude',-90,90)
    longitude = number(payload['longitude'],'longitude',-180,180)
    accuracy = number(payload['accuracy_metres'],'accuracy_metres',0,5000)
    geometry = workplace_geometry(geometry['latitude'],geometry['longitude'],geometry['radius_metres'],geometry['maximum_accuracy_metres'])
    if accuracy > Decimal(geometry['maximum_accuracy_metres']):
        raise ValidationError({'accuracy_metres':'GPS accuracy is insufficient for this workplace. Obtain a fresh, more accurate position.'})
    try:
        captured = parse_datetime(payload['captured_at']) if isinstance(payload['captured_at'],str) else None
    except (ValueError,TypeError):
        captured = None
    if captured is None or timezone.is_naive(captured):
        raise ValidationError({'captured_at':'Provide the GPS capture timestamp with its time zone.'})
    now = now or timezone.now()
    if timezone.is_naive(now):
        raise ValueError('Server validation time must be timezone-aware.')
    if captured < now-timedelta(seconds=120) or captured > now+timedelta(seconds=15):
        raise ValidationError({'captured_at':'GPS position is stale or ahead of server time. Obtain a fresh position.'})
    distance = distance_metres(latitude,longitude,geometry['latitude'],geometry['longitude'])
    # Accept only if the entire reported uncertainty circle is within the site.
    # Do not round before deciding: display precision must not widen a geofence.
    if distance + float(accuracy) > float(geometry['radius_metres']):
        raise ValidationError({'location':'Your reported position and GPS uncertainty are outside the configured workplace boundary.'})
    return {'latitude':str(latitude),'longitude':str(longitude),'accuracy_metres':str(accuracy),
            'distance_metres':format(distance,'.3f'),'captured_at':captured.isoformat(),
            'received_at':now.isoformat(),'workplace_geometry':geometry}
