from django.db import migrations


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql': return
    for name in ['item','party','auditevent']:
        table=f'"ManufacturingMasters_{name}"'
        schema_editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        schema_editor.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        schema_editor.execute(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING (public.zentro_can_access(manufacturer_id))')
        write='public.zentro_can_access(manufacturer_id,true)'
        if name=='auditevent': write+= " AND actor_id::text=current_setting('zentro.user_id',true)"
        schema_editor.execute(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({write})')
        if name != 'auditevent':
            schema_editor.execute(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor != 'postgresql': return
    for name in ['item','party','auditevent']:
        table=f'"ManufacturingMasters_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update']:
            schema_editor.execute(f'DROP POLICY IF EXISTS {policy} ON {table}')
        schema_editor.execute(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY')
        schema_editor.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingMasters','0001_initial'),('core','0003_business_rls')]
    operations=[migrations.RunPython(enable,disable)]
