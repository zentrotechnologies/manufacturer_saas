"""Read-only deployment checks; never repair permissions automatically."""
import json
from pathlib import Path
from django.core.checks import Error, Warning, Tags, register
from django.db import connections


@register(Tags.database, deploy=True)
def runtime_database_security(app_configs=None, databases=None, **kwargs):
    if not databases:
        return [Warning('Runtime database security was not inspected. Repeat deployment checks with --database default using production runtime credentials.', id='core.W001')]
    required = json.loads(Path(__file__).with_name('rls_required_tables.json').read_text(encoding='utf-8'))
    errors = []
    for alias in databases:
        connection = connections[alias]
        if connection.vendor != 'postgresql':
            errors.append(Error('Production tenant isolation requires PostgreSQL.', id='core.E001'))
            continue
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT rolsuper,rolbypassrls,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=current_user')
                flags = cursor.fetchone()
                if flags is None or any(flags):
                    errors.append(Error('Runtime role must not be superuser, bypass RLS, create roles or create databases.', id='core.E002'))
                cursor.execute("SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,pg_has_role(current_user,c.relowner,'MEMBER'),(SELECT count(*) FROM pg_policy p WHERE p.polrelid=c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname=ANY(%s)", [required])
                observed = {row[0]: row[1:] for row in cursor.fetchall()}
                missing = [name for name in required if name not in observed or not observed[name][0] or not observed[name][1] or not observed[name][3]]
                if missing:
                    errors.append(Error('Required tenant tables are missing RLS, forced RLS or policies: ' + ', '.join(missing), id='core.E003'))
                if any(row[2] for row in observed.values()):
                    errors.append(Error('Runtime role owns or belongs to an owner of protected tables and could alter their security. Use separate migration ownership.', id='core.E004'))
                cursor.execute("SELECT has_schema_privilege(current_user,'public','CREATE')")
                if cursor.fetchone()[0]:
                    errors.append(Error('Runtime role can create objects in public schema. Remove schema CREATE from runtime credentials.', id='core.E005'))
                cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_roles r WHERE r.rolname<>current_user AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb) AND pg_has_role(current_user,r.oid,'MEMBER'))")
                if cursor.fetchone()[0]:
                    errors.append(Error('Runtime role belongs to an elevated database role. Remove inherited or switchable administrative membership.', id='core.E007'))
        except Exception:
            # Connection errors can contain credentials/DSNs: never interpolate them.
            errors.append(Error('Could not inspect runtime database security. Check private connection diagnostics and rerun.', id='core.E006'))
    return errors
