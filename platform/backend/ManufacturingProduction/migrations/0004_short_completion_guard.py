from django.db import migrations


def update_guard(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef('public.zentro_production_job_freeze()'::regprocedure)")
        definition=cursor.fetchone()[0]
    old="IF NEW.status IN ('completed','closed') THEN ignored:=ignored||ARRAY['completion_notes']; END IF;"
    new="IF OLD.status='in_progress' AND NEW.status='completed' OR OLD.status='completed' AND NEW.status='closed' THEN ignored:=ignored||ARRAY['completion_notes','unproduced_quantity']; END IF;"
    if old not in definition:raise RuntimeError('Unexpected production freeze definition; review before migration.')
    schema_editor.execute(definition.replace(old,new))


def restore_guard(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef('public.zentro_production_job_freeze()'::regprocedure)")
        definition=cursor.fetchone()[0]
    new="IF OLD.status='in_progress' AND NEW.status='completed' OR OLD.status='completed' AND NEW.status='closed' THEN ignored:=ignored||ARRAY['completion_notes','unproduced_quantity']; END IF;"
    old="IF NEW.status IN ('completed','closed') THEN ignored:=ignored||ARRAY['completion_notes']; END IF;"
    if new not in definition:raise RuntimeError('Unexpected production freeze definition; review before rollback.')
    schema_editor.execute(definition.replace(new,old))


class Migration(migrations.Migration):
    dependencies=[('ManufacturingProduction','0003_job_unproduced_quantity_and_more')]
    operations=[migrations.RunPython(update_guard,restore_guard)]
