from django.db import migrations


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('''
        CREATE FUNCTION public.zentro_can_access(tenant_id bigint, writing boolean DEFAULT false)
        RETURNS boolean LANGUAGE sql STABLE AS $$
            SELECT tenant_id::text = current_setting('zentro.manufacturer_id', true)
            AND EXISTS (
                SELECT 1 FROM public.core_membership m
                JOIN public.core_manufacturer t ON t.id = m.manufacturer_id
                JOIN public.auth_user u ON u.id = m.user_id
                WHERE m.manufacturer_id = tenant_id
                AND m.user_id::text = current_setting('zentro.user_id', true)
                AND m.active AND t.active AND u.is_active
                AND (NOT writing OR m.role = 'admin')
            )
        $$;
        ALTER TABLE core_workorder ENABLE ROW LEVEL SECURITY;
        ALTER TABLE core_workorder FORCE ROW LEVEL SECURITY;
        CREATE POLICY manufacturer_workorders ON core_workorder
        FOR SELECT USING (public.zentro_can_access(manufacturer_id));
        CREATE POLICY manufacturer_workorder_insert ON core_workorder
        FOR INSERT WITH CHECK (public.zentro_can_access(manufacturer_id, true));
        CREATE POLICY manufacturer_workorder_update ON core_workorder
        FOR UPDATE USING (public.zentro_can_access(manufacturer_id, true))
        WITH CHECK (public.zentro_can_access(manufacturer_id, true));
        ALTER TABLE core_orderevent ENABLE ROW LEVEL SECURITY;
        ALTER TABLE core_orderevent FORCE ROW LEVEL SECURITY;
        CREATE POLICY manufacturer_event_read ON core_orderevent
        FOR SELECT USING (EXISTS (SELECT 1 FROM core_workorder w WHERE w.id = order_id));
        CREATE POLICY manufacturer_event_insert ON core_orderevent
        FOR INSERT WITH CHECK (
            actor_id::text = current_setting('zentro.user_id', true)
            AND EXISTS (SELECT 1 FROM core_workorder w WHERE w.id = order_id
                        AND public.zentro_can_access(w.manufacturer_id, true))
        );
    ''')


def disable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for table, policies in [('core_orderevent', ['manufacturer_event_read', 'manufacturer_event_insert']),
                            ('core_workorder', ['manufacturer_workorders', 'manufacturer_workorder_insert', 'manufacturer_workorder_update'])]:
        for policy in policies:
            schema_editor.execute(f'DROP POLICY IF EXISTS {policy} ON {table}')
        schema_editor.execute(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY')
        schema_editor.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
    schema_editor.execute('DROP FUNCTION public.zentro_can_access(bigint, boolean)')


class Migration(migrations.Migration):
    dependencies = [('core', '0002_accountsession')]
    operations = [migrations.RunPython(enable, disable)]
