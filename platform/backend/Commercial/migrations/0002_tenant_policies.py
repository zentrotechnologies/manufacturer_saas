from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql': return
    editor=schema_editor
    editor.execute('ALTER TABLE "Commercial_document" ADD CONSTRAINT commercial_tenant_key UNIQUE(id,manufacturer_id)')
    for column in ['source_id','revision_of_id']:
        editor.execute(f'ALTER TABLE "Commercial_document" ADD CONSTRAINT commercial_{column}_tenant FOREIGN KEY ({column},manufacturer_id) REFERENCES "Commercial_document"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    tables=['document','line','event','numbersequence','attachment']
    for name in tables:
        table=f'"Commercial_{name}"'
        editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        editor.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        base='public.zentro_can_access(manufacturer_id)'
        write='public.zentro_can_access(manufacturer_id,true)'
        if name in ['line','event','attachment']:
            editor.execute(f'ALTER TABLE {table} ADD CONSTRAINT commercial_{name}_tenant FOREIGN KEY (document_id,manufacturer_id) REFERENCES "Commercial_document"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
            parent=f'EXISTS (SELECT 1 FROM "Commercial_document" d WHERE d.id=document_id AND d.manufacturer_id={table}.manufacturer_id)'
            base=f'({base} AND {parent})'; write=f'({write} AND {parent})'
        editor.execute(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({base})')
        if name=='event': write=f"({write} AND actor_id::text=current_setting('zentro.user_id',true))"
        if name=='attachment': write=f"({write} AND uploaded_by_id::text=current_setting('zentro.user_id',true))"
        editor.execute(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({write})')
        if name in ['document','line','numbersequence']:
            editor.execute(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
        if name=='line': editor.execute(f'CREATE POLICY tenant_delete ON {table} FOR DELETE USING ({write})')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql': return
    for name in ['document','line','event','numbersequence','attachment']:
        table=f'"Commercial_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update','tenant_delete']:
            schema_editor.execute(f'DROP POLICY IF EXISTS {policy} ON {table}')
        schema_editor.execute(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY')
        schema_editor.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
        if name in ['line','event','attachment']:
            schema_editor.execute(f'ALTER TABLE {table} DROP CONSTRAINT commercial_{name}_tenant')
    for column in ['source_id','revision_of_id']:
        schema_editor.execute(f'ALTER TABLE "Commercial_document" DROP CONSTRAINT commercial_{column}_tenant')
    schema_editor.execute('ALTER TABLE "Commercial_document" DROP CONSTRAINT commercial_tenant_key')


class Migration(migrations.Migration):
    dependencies=[('Commercial','0001_initial'),('core','0003_business_rls')]
    operations=[migrations.RunPython(enable,disable)]
