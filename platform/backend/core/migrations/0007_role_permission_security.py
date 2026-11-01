from django.db import migrations

LIMITS = '{"admin":{"access":{"read":true,"manage":false,"export":false},"accounting":{"read":true,"manage":true,"export":false},"accounts":{"read":true,"manage":true,"export":false},"attendance":{"read":true,"manage":false,"export":false},"commercial":{"read":true,"manage":true,"export":false},"engineering":{"read":true,"manage":true,"export":false},"fulfilment":{"read":true,"manage":true,"export":false},"journals":{"read":true,"manage":true,"export":false},"ledger":{"read":true,"manage":false,"export":false},"masters":{"read":true,"manage":true,"export":false},"notifications":{"read":true,"manage":true,"export":false},"orders":{"read":true,"manage":true,"export":false},"overview":{"read":true,"manage":false,"export":false},"people":{"read":true,"manage":true,"export":false},"permissions":{"read":true,"manage":true,"export":false},"posting":{"read":true,"manage":true,"export":false},"production":{"read":true,"manage":true,"export":false},"reports":{"read":true,"manage":false,"export":true},"requests":{"read":true,"manage":true,"export":false},"reviews":{"read":true,"manage":true,"export":false},"security":{"read":true,"manage":false,"export":false},"settings":{"read":true,"manage":true,"export":false},"shipments":{"read":true,"manage":true,"export":false},"supply":{"read":true,"manage":true,"export":false},"workflows":{"read":true,"manage":false,"export":false},"workplaces":{"read":true,"manage":true,"export":false}},"employee":{"access":{"read":false,"manage":false,"export":false},"accounting":{"read":false,"manage":false,"export":false},"accounts":{"read":false,"manage":false,"export":false},"attendance":{"read":true,"manage":false,"export":false},"commercial":{"read":true,"manage":false,"export":false},"engineering":{"read":true,"manage":false,"export":false},"fulfilment":{"read":true,"manage":false,"export":false},"journals":{"read":false,"manage":false,"export":false},"ledger":{"read":false,"manage":false,"export":false},"masters":{"read":true,"manage":false,"export":false},"notifications":{"read":true,"manage":false,"export":false},"orders":{"read":true,"manage":false,"export":false},"overview":{"read":true,"manage":false,"export":false},"people":{"read":true,"manage":false,"export":false},"permissions":{"read":false,"manage":false,"export":false},"posting":{"read":false,"manage":false,"export":false},"production":{"read":true,"manage":false,"export":false},"reports":{"read":true,"manage":false,"export":false},"requests":{"read":true,"manage":false,"export":false},"reviews":{"read":false,"manage":false,"export":false},"security":{"read":true,"manage":false,"export":false},"settings":{"read":false,"manage":false,"export":false},"shipments":{"read":true,"manage":false,"export":false},"supply":{"read":true,"manage":false,"export":false},"workflows":{"read":true,"manage":false,"export":false},"workplaces":{"read":true,"manage":false,"export":false}}}'


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql': return
    sql = schema_editor.execute
    sql("""CREATE FUNCTION public.zentro_permission_admin(tenant_id bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT EXISTS(SELECT 1 FROM auth_user WHERE id::text=current_setting('zentro.user_id',true) AND is_active AND is_superuser)
        OR public.zentro_can_access(tenant_id,true)
    $$""")
    for table in ('core_rolepermissionpolicy','core_rolepermissionevent'):
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read = 'public.zentro_permission_admin(manufacturer_id)'
        if table.endswith('policy'): read += ' OR public.zentro_can_access(manufacturer_id)'
        sql(f'CREATE POLICY role_permission_read ON {table} FOR SELECT USING ({read})')
        sql(f'CREATE POLICY role_permission_insert ON {table} FOR INSERT WITH CHECK (public.zentro_permission_admin(manufacturer_id))')
    sql('CREATE POLICY role_permission_update ON core_rolepermissionpolicy FOR UPDATE USING (public.zentro_permission_admin(manufacturer_id)) WITH CHECK (public.zentro_permission_admin(manufacturer_id))')
    sql('ALTER TABLE core_rolepermissionevent ADD CONSTRAINT role_event_same_tenant FOREIGN KEY (policy_id,manufacturer_id) REFERENCES core_rolepermissionpolicy(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql("""CREATE FUNCTION public.zentro_role_policy_guard() RETURNS trigger LANGUAGE plpgsql AS $body$
    DECLARE limits jsonb; module text; action text; value jsonb;
    BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Permission policies are retained'; END IF;
      IF NOT public.zentro_permission_admin(NEW.manufacturer_id) THEN RAISE EXCEPTION 'Permission administrator required'; END IF;
      limits := '__JSON__'::jsonb -> NEW.role;
      IF limits IS NULL OR jsonb_typeof(NEW.rules)<>'object' OR (SELECT count(*) FROM jsonb_object_keys(NEW.rules))<>(SELECT count(*) FROM jsonb_object_keys(limits))
      THEN RAISE EXCEPTION 'Complete known role permission matrix required'; END IF;
      FOR module,value IN SELECT * FROM jsonb_each(limits) LOOP
        IF NOT NEW.rules ? module OR jsonb_typeof(NEW.rules->module)<>'object'
          OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(NEW.rules->module) key) IS DISTINCT FROM ARRAY['export','manage','read']
        THEN RAISE EXCEPTION 'Explicit View, Manage and Export required'; END IF;
        FOREACH action IN ARRAY ARRAY['read','manage','export'] LOOP
          IF jsonb_typeof(NEW.rules->module->action)<>'boolean' OR
             ((NEW.rules->module->>action)::boolean AND NOT (value->>action)::boolean)
          THEN RAISE EXCEPTION 'Role authority cannot be expanded'; END IF;
        END LOOP;
        IF module IN ('overview','security','permissions','accounts') AND NEW.rules->module<>value THEN RAISE EXCEPTION 'Protected permission is fixed'; END IF;
        IF NOT (NEW.rules->module->>'read')::boolean AND ((NEW.rules->module->>'manage')::boolean OR (NEW.rules->module->>'export')::boolean)
          THEN RAISE EXCEPTION 'View required before Manage or Export'; END IF;
      END LOOP;
      IF TG_OP='INSERT' AND NEW.version<>1 THEN RAISE EXCEPTION 'First permission revision must be one'; END IF;
      IF TG_OP='UPDATE' AND (NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.role<>OLD.role OR NEW.version<>OLD.version+1)
        THEN RAISE EXCEPTION 'Permission identity is fixed and version must advance'; END IF;
      RETURN NEW;
    END $body$""".replace('__JSON__', LIMITS))
    sql('CREATE TRIGGER role_policy_guard BEFORE INSERT OR UPDATE OR DELETE ON core_rolepermissionpolicy FOR EACH ROW EXECUTE FUNCTION public.zentro_role_policy_guard()')
    sql("""CREATE FUNCTION public.zentro_role_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE current_policy core_rolepermissionpolicy; actor_name text;
    BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Permission history is immutable'; END IF;
      SELECT * INTO current_policy FROM core_rolepermissionpolicy WHERE id=NEW.policy_id AND manufacturer_id=NEW.manufacturer_id;
      SELECT username INTO actor_name FROM auth_user WHERE id=NEW.actor_id AND is_active;
      IF current_policy.id IS NULL OR actor_name IS NULL OR NOT public.zentro_permission_admin(NEW.manufacturer_id)
        OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR NEW.actor_label IS DISTINCT FROM actor_name OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000
        OR NEW.version<>current_policy.version
        OR NEW.snapshot IS DISTINCT FROM jsonb_build_object('role',current_policy.role,'rules',current_policy.rules,'version',current_policy.version)
      THEN RAISE EXCEPTION 'Exact permission actor, reason and snapshot required'; END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE TRIGGER role_event_guard BEFORE INSERT OR UPDATE OR DELETE ON core_rolepermissionevent FOR EACH ROW EXECUTE FUNCTION public.zentro_role_event_guard()')
    sql("""CREATE FUNCTION public.zentro_role_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM core_rolepermissionevent WHERE policy_id=NEW.id AND manufacturer_id=NEW.manufacturer_id AND version=NEW.version
        AND snapshot=jsonb_build_object('role',NEW.role,'rules',NEW.rules,'version',NEW.version))
      THEN RAISE EXCEPTION 'Every permission revision requires history'; END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE CONSTRAINT TRIGGER role_audit_required AFTER INSERT OR UPDATE ON core_rolepermissionpolicy DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_role_audit_required()')
    sql("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON core_rolepermissionpolicy TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON core_rolepermissionevent TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE core_rolepermissionpolicy_id_seq,core_rolepermissionevent_id_seq TO zentro_manufacturer_app;
    END IF; END $$""")


class Migration(migrations.Migration):
    dependencies = [('core','0006_role_permission_policies')]
    operations = [migrations.RunPython(enable)]
