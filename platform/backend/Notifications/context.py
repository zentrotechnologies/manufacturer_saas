from contextlib import contextmanager
from django.db import connection,transaction


@contextmanager
def worker_scope():
    """Permit queue-only operations; never grant access to business tables."""
    with transaction.atomic():
        previous=''
        if connection.vendor=='postgresql':
            with connection.cursor() as c:
                c.execute("SELECT current_setting('zentro.notification_worker',true)");previous=c.fetchone()[0] or ''
                c.execute("SELECT set_config('zentro.notification_worker','on',true)")
        try:yield
        finally:
            if connection.vendor=='postgresql' and not connection.needs_rollback:
                with connection.cursor() as c:c.execute("SELECT set_config('zentro.notification_worker',%s,true)",[previous])
