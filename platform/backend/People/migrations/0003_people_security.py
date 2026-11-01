from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('ALTER TABLE "People_profile" ADD CONSTRAINT people_member_tenant FOREIGN KEY(membership_id,manufacturer_id) REFERENCES core_membership(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for name in ['reportingline','event']:
        column='employee_id'
        sql(f'ALTER TABLE "People_{name}" ADD CONSTRAINT people_{name}_employee_tenant FOREIGN KEY({column},manufacturer_id) REFERENCES "People_profile"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "People_reportingline" ADD CONSTRAINT people_manager_tenant FOREIGN KEY(manager_id,manufacturer_id) REFERENCES core_membership(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_people_read(tenant_id bigint,member_id bigint) RETURNS boolean
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT public.zentro_can_access(tenant_id) AND EXISTS (
        SELECT 1 FROM public.core_membership target WHERE target.id=member_id AND target.manufacturer_id=tenant_id
        AND (target.user_id::text=current_setting('zentro.user_id',true)
          OR public.zentro_can_access(tenant_id,true)
          OR EXISTS (SELECT 1 FROM public."People_reportingline" r JOIN public."People_profile" p ON p.id=r.employee_id
             JOIN public.core_membership m ON m.id=r.manager_id
             WHERE p.membership_id=member_id AND r.active AND m.active AND target.active
             AND m.user_id::text=current_setting('zentro.user_id',true))))
    $$''')
    for name in ['profile','reportingline','event']:
        table=f'"People_{name}"'
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_people_read(manufacturer_id,membership_id)' if name=='profile' else 'EXISTS (SELECT 1 FROM "People_profile" p WHERE p.id=employee_id)'
        if name=='event':read="EXISTS (SELECT 1 FROM \"People_profile\" p JOIN core_membership m ON m.id=p.membership_id WHERE p.id=employee_id AND (public.zentro_can_access(p.manufacturer_id,true) OR m.user_id::text=current_setting('zentro.user_id',true)))"
        sql(f'CREATE POLICY people_read ON {table} FOR SELECT USING ({read})')
        write='public.zentro_can_access(manufacturer_id,true)'
        actor={'event':'actor_id','reportingline':'assigned_by_id'}.get(name)
        insert=write+(f" AND {actor}::text=current_setting('zentro.user_id',true)" if actor else '')
        sql(f'CREATE POLICY people_insert ON {table} FOR INSERT WITH CHECK ({insert})')
        if name!='event':sql(f'CREATE POLICY people_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
    sql('''CREATE FUNCTION public.zentro_profile_provision() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
      SET search_path=pg_catalog,public AS $$ BEGIN
      INSERT INTO public."People_profile"(manufacturer_id,membership_id,employee_code,department,designation,work_location,employment_type,notes,version,updated_at)
        VALUES(NEW.manufacturer_id,NEW.id,'','','','','','',0,clock_timestamp());
      RETURN NEW; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_profile_provision() FROM PUBLIC')
    sql('CREATE TRIGGER people_profile_provision AFTER INSERT ON core_membership FOR EACH ROW EXECUTE FUNCTION public.zentro_profile_provision()')
    sql('''CREATE FUNCTION public.zentro_profile_freeze() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF (NEW.manufacturer_id,NEW.membership_id) IS DISTINCT FROM (OLD.manufacturer_id,OLD.membership_id)
        THEN RAISE EXCEPTION 'Employee profile owner is immutable'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER people_profile_freeze BEFORE UPDATE ON "People_profile" FOR EACH ROW EXECUTE FUNCTION public.zentro_profile_freeze()')
    sql('''CREATE FUNCTION public.zentro_reporting_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE target_member bigint; cyclic boolean; BEGIN
      SELECT membership_id INTO target_member FROM "People_profile" WHERE id=NEW.employee_id;
      IF NEW.manager_id=target_member THEN RAISE EXCEPTION 'Employees cannot report to themselves'; END IF;
      IF TG_OP='UPDATE' AND ((to_jsonb(NEW)-ARRAY['active','ended_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['active','ended_at'])
        OR NOT OLD.active OR NEW.active OR NEW.ended_at IS NULL)
        THEN RAISE EXCEPTION 'Reporting assignments are retained; end and create a new assignment'; END IF;
      IF TG_OP='INSERT' AND (NOT NEW.active OR NEW.ended_at IS NOT NULL OR NOT EXISTS
        (SELECT 1 FROM core_membership m JOIN auth_user u ON u.id=m.user_id WHERE m.id=NEW.manager_id AND m.active AND u.is_active))
        THEN RAISE EXCEPTION 'Assign an active reporting manager'; END IF;
      IF TG_OP='INSERT' THEN
        PERFORM 1 FROM core_manufacturer WHERE id=NEW.manufacturer_id FOR UPDATE;
        WITH RECURSIVE chain(member_id,path) AS (
          SELECT NEW.manager_id,ARRAY[NEW.manager_id]::bigint[]
          UNION ALL SELECT r.manager_id,c.path||r.manager_id FROM chain c
          JOIN "People_profile" p ON p.membership_id=c.member_id JOIN "People_reportingline" r ON r.employee_id=p.id
          WHERE r.active AND NOT r.manager_id=ANY(c.path) AND cardinality(c.path)<1000
        ) SELECT EXISTS(SELECT 1 FROM chain WHERE member_id=target_member) INTO cyclic;
        IF cyclic THEN RAISE EXCEPTION 'Reporting assignment creates a cycle'; END IF;
      END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER people_reporting_guard BEFORE INSERT OR UPDATE ON "People_reportingline" FOR EACH ROW EXECUTE FUNCTION public.zentro_reporting_guard()')
    sql('''CREATE FUNCTION public.zentro_employee_reactivation_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF (NEW.user_id,NEW.manufacturer_id) IS DISTINCT FROM (OLD.user_id,OLD.manufacturer_id)
        THEN RAISE EXCEPTION 'Membership user and manufacturer are immutable'; END IF;
      IF NEW.active AND NOT OLD.active AND NEW.role='employee'
        AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND (rolsuper OR rolbypassrls))
        AND NOT public.zentro_can_access(NEW.manufacturer_id,true)
      THEN RAISE EXCEPTION 'Only an assigned Manufacturer Admin can reactivate an employee' USING ERRCODE='42501'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER people_employee_reactivation_guard BEFORE UPDATE ON core_membership FOR EACH ROW EXECUTE FUNCTION public.zentro_employee_reactivation_guard()')
    sql('''CREATE FUNCTION public.zentro_membership_proofs_revoke() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
      SET search_path=pg_catalog,public AS $$ BEGIN
      IF TG_OP='UPDATE' AND (NEW.active,NEW.role) IS NOT DISTINCT FROM (OLD.active,OLD.role) THEN RETURN NEW; END IF;
      PERFORM 1 FROM public.auth_user WHERE id=NEW.user_id FOR UPDATE;
      IF EXISTS(SELECT 1 FROM public.core_accountsession WHERE user_id=NEW.user_id)
        OR EXISTS(SELECT 1 FROM public."Identity_challenge" WHERE user_id=NEW.user_id AND consumed_at IS NULL) THEN
        UPDATE public.core_accountsession SET revoked=true,updated_at=clock_timestamp() WHERE user_id=NEW.user_id
          AND NOT EXISTS(SELECT 1 FROM public.auth_user u WHERE u.id=NEW.user_id AND u.is_superuser);
        UPDATE public."Identity_challenge" SET consumed_at=clock_timestamp() WHERE user_id=NEW.user_id AND consumed_at IS NULL
          AND (manufacturer_id=NEW.manufacturer_id OR NOT EXISTS(SELECT 1 FROM public.auth_user u WHERE u.id=NEW.user_id AND u.is_superuser));
        INSERT INTO public."Identity_event"(user_id,manufacturer_id,challenge_id,action,purpose,identifier_hash,source_hash,created_at)
          VALUES(NEW.user_id,NEW.manufacturer_id,NULL,'membership_access_changed','password','','',clock_timestamp());
      END IF;
      RETURN NEW; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_membership_proofs_revoke() FROM PUBLIC')
    sql('CREATE TRIGGER people_membership_proofs_revoke AFTER INSERT OR UPDATE ON core_membership FOR EACH ROW EXECUTE FUNCTION public.zentro_membership_proofs_revoke()')


def seed(apps,schema_editor):
    Profile=apps.get_model('People','Profile')
    for member in apps.get_model('core','Membership').objects.all():
        Profile.objects.get_or_create(membership_id=member.pk,defaults={'manufacturer_id':member.manufacturer_id})


class Migration(migrations.Migration):
    dependencies=[('People','0002_profile_people_profile_tenant_key'),('core','0005_membership_membership_tenant_key'),('Identity','0005_canonical_identity')]
    operations=[migrations.RunPython(enable),migrations.RunPython(seed,migrations.RunPython.noop)]
