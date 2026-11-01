from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for name in ['challenge','ratebucket','event']:
        table=f'"Identity_{name}"'
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read="current_setting('zentro.auth_operation',true)='on'"
        if name=='event':read+=" OR public.zentro_access_admin() OR (user_id::text=current_setting('zentro.user_id',true) AND EXISTS (SELECT 1 FROM auth_user u WHERE u.id=user_id AND u.is_active))"
        sql(f'CREATE POLICY identity_read ON {table} FOR SELECT USING ({read})')
        sql(f"CREATE POLICY identity_insert ON {table} FOR INSERT WITH CHECK (current_setting('zentro.auth_operation',true)='on')")
        if name!='event':sql(f"CREATE POLICY identity_update ON {table} FOR UPDATE USING (current_setting('zentro.auth_operation',true)='on') WITH CHECK (current_setting('zentro.auth_operation',true)='on')")
    sql('''CREATE FUNCTION public.zentro_challenge_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['attempts','consumed_at','delivered']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['attempts','consumed_at','delivered'])
        OR NEW.attempts<OLD.attempts OR (OLD.delivered AND NOT NEW.delivered)
        OR (OLD.consumed_at IS NOT NULL AND NEW.consumed_at IS DISTINCT FROM OLD.consumed_at)
      THEN RAISE EXCEPTION 'Email challenge identity, expiry and consumed state are immutable'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER identity_challenge_guard BEFORE UPDATE ON "Identity_challenge" FOR EACH ROW EXECUTE FUNCTION public.zentro_challenge_guard()')


class Migration(migrations.Migration):
    dependencies=[('Identity','0001_initial'),('PlatformAccess','0002_access_security')]
    operations=[migrations.RunPython(enable)]
