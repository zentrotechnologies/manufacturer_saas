from contextlib import contextmanager
from django.db import connection,transaction


@contextmanager
def authentication_scope():
    with transaction.atomic():
        previous=''
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('zentro.auth_operation',true)")
                previous=cursor.fetchone()[0] or ''
                cursor.execute("SELECT set_config('zentro.auth_operation','on',true)")
        try:
            yield
        finally:
            if connection.vendor=='postgresql' and not connection.needs_rollback:
                with connection.cursor() as cursor:cursor.execute("SELECT set_config('zentro.auth_operation',%s,true)",[previous])
