from contextlib import contextmanager
from django.db import connection, transaction
from django.conf import settings


def set_context(user_id='', manufacturer_id=''):
    if connection.vendor == 'postgresql':
        if not connection.in_atomic_block:
            raise RuntimeError('Tenant context requires an active transaction.')
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('zentro.user_id', %s, true), set_config('zentro.manufacturer_id', %s, true), set_config('zentro.local_pilot', %s, true)",
                           [str(user_id), str(manufacturer_id), 'on' if settings.DEBUG and settings.ALLOW_LOCAL_PILOT_ACCESS else 'off'])


@contextmanager
def tenant_scope(user_id, manufacturer_id):
    """Explicit context for background work; restore context after nested use."""
    with transaction.atomic():
        previous = ('', '')
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('zentro.user_id', true), current_setting('zentro.manufacturer_id', true)")
                previous = tuple(value or '' for value in cursor.fetchone())
        set_context(user_id, manufacturer_id)
        try:
            yield
        finally:
            if not connection.needs_rollback:
                set_context(*previous)
