from django.db import migrations
import json


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql': return
    sql=schema_editor.execute
    sql("ALTER TABLE core_membership ADD CONSTRAINT membership_custom_role_tenant FOREIGN KEY(assigned_role_id,manufacturer_id) REFERENCES core_manufacturerrole(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED")
    sql("ALTER TABLE core_membership ADD CONSTRAINT custom_role_employee_only CHECK(assigned_role_id IS NULL OR role='employee')")
    for table in ['core_manufacturerentitlement','core_manufacturerrole','core_permissionchange']:
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_permission_admin(manufacturer_id)' if table.endswith('permissionchange') else 'public.zentro_permission_admin(manufacturer_id) OR public.zentro_can_access(manufacturer_id)'
        write='public.zentro_access_admin()' if table.endswith('entitlement') else 'public.zentro_permission_admin(manufacturer_id)'
        sql(f'CREATE POLICY custom_access_read ON {table} FOR SELECT USING ({read})')
        sql(f'CREATE POLICY custom_access_insert ON {table} FOR INSERT WITH CHECK ({write})')
        if not table.endswith('permissionchange'):
            sql(f'CREATE POLICY custom_access_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
    sql("""CREATE FUNCTION public.zentro_custom_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE module text; action text; limits jsonb;
    BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Permission records are retained'; END IF;
      IF TG_TABLE_NAME='core_manufacturerentitlement' AND NOT public.zentro_access_admin() THEN RAISE EXCEPTION 'Platform entitlement administrator required'; END IF;
      IF TG_TABLE_NAME='core_manufacturerrole' AND (NOT public.zentro_permission_admin(NEW.manufacturer_id) OR public.zentro_access_admin()) THEN RAISE EXCEPTION 'Manufacturer Admin manages custom roles'; END IF;
      limits := '__LIMITS__'::jsonb;
      IF jsonb_typeof(NEW.rules)<>'object' OR (SELECT count(*) FROM jsonb_object_keys(NEW.rules))<>(SELECT count(*) FROM jsonb_object_keys(limits)) THEN RAISE EXCEPTION 'Complete permission matrix required'; END IF;
      FOR module IN SELECT jsonb_object_keys(limits) LOOP
        IF NOT NEW.rules ? module OR jsonb_typeof(NEW.rules->module)<>'object' OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(NEW.rules->module) key) IS DISTINCT FROM ARRAY['export','manage','read'] THEN RAISE EXCEPTION 'Known actions required'; END IF;
        FOREACH action IN ARRAY ARRAY['read','manage','export'] LOOP
          IF jsonb_typeof(NEW.rules->module->action)<>'boolean' OR ((NEW.rules->module->>action)::boolean AND NOT (limits->module->>action)::boolean) THEN RAISE EXCEPTION 'Unsupported permission'; END IF;
          IF TG_TABLE_NAME='core_manufacturerrole' AND (NEW.rules->module->>action)::boolean THEN
            IF module IN ('permissions','accounts','settings','access') OR (module NOT IN ('orders','masters','commercial','engineering','supply','production','fulfilment','shipments') AND action='manage') THEN RAISE EXCEPTION 'Reserved authority'; END IF;
            IF EXISTS(SELECT 1 FROM core_manufacturerentitlement e WHERE e.manufacturer_id=NEW.manufacturer_id AND NOT coalesce((e.rules->module->>action)::boolean,false)) THEN RAISE EXCEPTION 'Company entitlement exceeded'; END IF;
          END IF;
        END LOOP;
        IF NOT (NEW.rules->module->>'read')::boolean AND ((NEW.rules->module->>'manage')::boolean OR (NEW.rules->module->>'export')::boolean) THEN RAISE EXCEPTION 'View required'; END IF;
      END LOOP;
      IF TG_TABLE_NAME='core_manufacturerrole' AND (NEW.rules->'overview'<>limits->'overview' OR NEW.rules->'security'<>limits->'security') THEN RAISE EXCEPTION 'Overview and personal security are protected'; END IF;
      IF TG_OP='INSERT' AND NEW.version<>1 THEN RAISE EXCEPTION 'First revision must be one'; END IF;
      IF TG_OP='UPDATE' AND (NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.version<>OLD.version+1) THEN RAISE EXCEPTION 'Tenant is immutable and revision must advance'; END IF;
      RETURN NEW;
    END $$""".replace('__LIMITS__', '{"access": {"read": true, "manage": false, "export": false}, "accounting": {"read": true, "manage": true, "export": false}, "accounts": {"read": true, "manage": true, "export": false}, "attendance": {"read": true, "manage": false, "export": false}, "commercial": {"read": true, "manage": true, "export": false}, "engineering": {"read": true, "manage": true, "export": false}, "fulfilment": {"read": true, "manage": true, "export": false}, "journals": {"read": true, "manage": true, "export": false}, "ledger": {"read": true, "manage": false, "export": false}, "masters": {"read": true, "manage": true, "export": false}, "notifications": {"read": true, "manage": true, "export": false}, "orders": {"read": true, "manage": true, "export": false}, "overview": {"read": true, "manage": false, "export": false}, "people": {"read": true, "manage": true, "export": false}, "permissions": {"read": true, "manage": true, "export": false}, "posting": {"read": true, "manage": true, "export": false}, "production": {"read": true, "manage": true, "export": false}, "reports": {"read": true, "manage": false, "export": true}, "requests": {"read": true, "manage": true, "export": false}, "reviews": {"read": true, "manage": true, "export": false}, "security": {"read": true, "manage": false, "export": false}, "settings": {"read": true, "manage": true, "export": false}, "shipments": {"read": true, "manage": true, "export": false}, "supply": {"read": true, "manage": true, "export": false}, "workflows": {"read": true, "manage": false, "export": false}, "workplaces": {"read": true, "manage": true, "export": false}}'))
    for table in ['core_manufacturerentitlement','core_manufacturerrole']:
        sql(f'CREATE TRIGGER custom_revision_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION public.zentro_custom_revision_guard()')
    sql("""CREATE FUNCTION public.zentro_custom_history_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Permission history is immutable'; END IF;
      IF NOT public.zentro_permission_admin(NEW.manufacturer_id) OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR length(btrim(NEW.reason))<10 OR NEW.actor_label IS DISTINCT FROM (SELECT username FROM auth_user WHERE id=NEW.actor_id AND is_active)
      THEN RAISE EXCEPTION 'Exact active actor and reason required'; END IF;
      IF NEW.kind='entitlement' AND NOT EXISTS(SELECT 1 FROM core_manufacturerentitlement e WHERE e.id=NEW.target AND e.manufacturer_id=NEW.manufacturer_id AND NEW.snapshot=jsonb_build_object('rules',e.rules,'version',e.version)) THEN RAISE EXCEPTION 'Exact entitlement snapshot required'; END IF;
      IF NEW.kind='role' AND NOT EXISTS(SELECT 1 FROM core_manufacturerrole r WHERE r.id=NEW.target AND r.manufacturer_id=NEW.manufacturer_id AND NEW.snapshot=jsonb_build_object('id',r.id,'name',r.name,'active',r.active,'version',r.version,'rules',r.rules)) THEN RAISE EXCEPTION 'Exact role snapshot required'; END IF;
      IF NEW.kind NOT IN ('entitlement','role','assignment') THEN RAISE EXCEPTION 'Unknown history kind'; END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE TRIGGER custom_history_guard BEFORE INSERT OR UPDATE OR DELETE ON core_permissionchange FOR EACH ROW EXECUTE FUNCTION public.zentro_custom_history_guard()')
    sql("""CREATE FUNCTION public.zentro_custom_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE change_kind text; snap jsonb; BEGIN
      IF TG_TABLE_NAME='core_manufacturerrole' THEN change_kind:='role'; snap:=jsonb_build_object('id',NEW.id,'name',NEW.name,'active',NEW.active,'version',NEW.version,'rules',NEW.rules);
      ELSE change_kind:='entitlement'; snap:=jsonb_build_object('rules',NEW.rules,'version',NEW.version); END IF;
      IF NOT EXISTS(SELECT 1 FROM core_permissionchange e WHERE e.manufacturer_id=NEW.manufacturer_id AND e.kind=change_kind AND e.target=NEW.id AND e.snapshot=snap) THEN RAISE EXCEPTION 'Every permission revision requires history'; END IF;
      RETURN NEW;
    END $$""")
    for table in ['core_manufacturerentitlement','core_manufacturerrole']:
        sql(f'CREATE CONSTRAINT TRIGGER custom_audit_required AFTER INSERT OR UPDATE ON {table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_custom_audit_required()')
    sql("""CREATE FUNCTION public.zentro_assignment_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NEW.assigned_role_id IS NOT DISTINCT FROM OLD.assigned_role_id THEN RETURN NEW; END IF;
      IF NOT public.zentro_permission_admin(NEW.manufacturer_id) OR public.zentro_access_admin() OR NEW.role<>'employee' OR NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.user_id<>OLD.user_id THEN RAISE EXCEPTION 'Manufacturer Admin assigns employee roles within one company'; END IF;
      IF NEW.assigned_role_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM core_manufacturerrole r WHERE r.id=NEW.assigned_role_id AND r.manufacturer_id=NEW.manufacturer_id AND r.active) THEN RAISE EXCEPTION 'Active own-company role required'; END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE TRIGGER custom_assignment_guard BEFORE UPDATE ON core_membership FOR EACH ROW EXECUTE FUNCTION public.zentro_assignment_guard()')
    sql("""CREATE FUNCTION public.zentro_assignment_audit_required() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$ BEGIN
      IF NEW.assigned_role_id IS DISTINCT FROM OLD.assigned_role_id AND NOT EXISTS(SELECT 1 FROM core_permissionchange e
        WHERE e.manufacturer_id=NEW.manufacturer_id AND e.kind='assignment' AND e.target=NEW.id AND e.created_at>=transaction_timestamp()
        AND e.snapshot=jsonb_build_object('previous_role_id',OLD.assigned_role_id,'role_id',NEW.assigned_role_id)) THEN RAISE EXCEPTION 'Every role assignment requires exact retained history'; END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE CONSTRAINT TRIGGER custom_assignment_audit_required AFTER UPDATE ON core_membership DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_assignment_audit_required()')
    # Operational writes are separately authorized at the endpoint. This function
    # expands tenant RLS only for explicit active operational roles, never owners.
    sql("""CREATE FUNCTION public.zentro_operational_write(tenant_id bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT public.zentro_can_access(tenant_id,true) OR (public.zentro_can_access(tenant_id) AND EXISTS(
        SELECT 1 FROM core_membership m JOIN core_manufacturerrole r ON r.id=m.assigned_role_id AND r.manufacturer_id=m.manufacturer_id
        WHERE m.manufacturer_id=tenant_id AND m.user_id::text=current_setting('zentro.user_id',true) AND m.active AND r.active
        AND EXISTS(SELECT 1 FROM jsonb_each(r.rules) rule WHERE rule.key IN ('orders','masters','commercial','engineering','supply','production','fulfilment','shipments','reports')
          AND (coalesce((rule.value->>'manage')::boolean,false) OR coalesce((rule.value->>'export')::boolean,false))
          AND NOT EXISTS(SELECT 1 FROM core_manufacturerentitlement e WHERE e.manufacturer_id=tenant_id
            AND NOT (coalesce((e.rules->rule.key->>'manage')::boolean,false) OR coalesce((e.rules->rule.key->>'export')::boolean,false))))))
    $$""")
    # Preserve all existing policy predicates and actor/row conditions.
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT tablename,policyname,qual,with_check FROM pg_policies WHERE schemaname='public'")
        policies=cursor.fetchall()
    prefixes=('ManufacturingMasters_','ManufacturingEngineering_','ManufacturingSupply_','ManufacturingProduction_','ManufacturingFulfilment_','ManufacturingReports_','Commercial_')
    for table, name, qual, check in policies:
        if not table.startswith(prefixes) and table not in ('core_workorder','core_orderevent'): continue
        def changed(value):
            import re
            return re.sub(r'zentro_can_access\(([^,()]+), true\)',r'zentro_operational_write(\1)',value) if value else value
        parts=[]
        if qual and changed(qual)!=qual: parts.append('USING ('+changed(qual)+')')
        if check and changed(check)!=check: parts.append('WITH CHECK ('+changed(check)+')')
        if parts: sql('ALTER POLICY '+schema_editor.quote_name(name)+' ON '+schema_editor.quote_name(table)+' '+' '.join(parts))
    sql("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON core_manufacturerentitlement,core_manufacturerrole TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON core_permissionchange TO zentro_manufacturer_app;
      GRANT UPDATE(assigned_role_id) ON core_membership TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE core_manufacturerentitlement_id_seq,core_manufacturerrole_id_seq,core_permissionchange_id_seq TO zentro_manufacturer_app;
    END IF; END $$""")


class Migration(migrations.Migration):
    dependencies=[('core','0008_manufacturerentitlement_manufacturerrole_and_more'),('ManufacturingReports','0003_low_stock_export'),('ManufacturingFulfilment','0004_shipping_security')]
    operations=[migrations.RunPython(enable)]
