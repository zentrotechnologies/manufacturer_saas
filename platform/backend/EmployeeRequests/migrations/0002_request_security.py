from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,column,target in [('request','employee','core_membership'),('request','request_type','"EmployeeRequests_requesttype"'),
        ('approver','request','"EmployeeRequests_request"'),('approver','manager','core_membership'),
        ('event','request','"EmployeeRequests_request"'),('typeevent','request_type','"EmployeeRequests_requesttype"')]:
        sql(f'ALTER TABLE "EmployeeRequests_{table}" ADD CONSTRAINT requests_{table}_{column}_tenant FOREIGN KEY ({column}_id,manufacturer_id) REFERENCES {target}(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_request_own(request_id bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT EXISTS(SELECT 1 FROM public."EmployeeRequests_request" r JOIN public.core_membership m ON m.id=r.employee_id
        WHERE r.id=request_id AND m.user_id::text=current_setting('zentro.user_id',true) AND public.zentro_can_access(r.manufacturer_id)) $$''')
    sql('''CREATE FUNCTION public.zentro_request_read(request_id bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT EXISTS(SELECT 1 FROM public."EmployeeRequests_request" r WHERE r.id=request_id AND public.zentro_can_access(r.manufacturer_id)
        AND (public.zentro_can_access(r.manufacturer_id,true) OR public.zentro_request_own(r.id)
          OR (r.status<>'draft' AND EXISTS(SELECT 1 FROM public."EmployeeRequests_approver" a JOIN public.core_membership m ON m.id=a.manager_id
             WHERE a.request_id=r.id AND a.revision=r.revision AND m.active AND m.user_id::text=current_setting('zentro.user_id',true))))) $$''')
    for table in ['requesttype','request','approver','event','typeevent']:
        name=f'"EmployeeRequests_{table}"';admin='public.zentro_can_access(manufacturer_id,true)'
        sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {name} FORCE ROW LEVEL SECURITY')
        if table=='requesttype':read='public.zentro_can_access(manufacturer_id)'
        elif table=='typeevent':read=admin
        elif table=='request':read='public.zentro_request_read(id)'
        else:read='public.zentro_request_read(request_id)'
        if table in ['approver','event']:
            read+=" AND (public.zentro_can_access(manufacturer_id,true) OR public.zentro_request_own(request_id) OR revision=(SELECT r.revision FROM public.\"EmployeeRequests_request\" r WHERE r.id=request_id))"
            if table=='event':read+=" AND (public.zentro_can_access(manufacturer_id,true) OR public.zentro_request_own(request_id) OR action IN ('submit','approve','reject','withdraw'))"
        sql(f'CREATE POLICY requests_read ON {name} FOR SELECT USING ({read})')
        if table in ['requesttype','typeevent']:write=admin
        elif table=='request':write="public.zentro_can_access(manufacturer_id) AND EXISTS(SELECT 1 FROM core_membership m WHERE m.id=employee_id AND m.user_id::text=current_setting('zentro.user_id',true))"
        elif table=='approver':write='public.zentro_request_own(request_id)'
        else:write="public.zentro_request_read(request_id) AND actor_id::text=current_setting('zentro.user_id',true)"
        if table=='typeevent':write+=" AND actor_id::text=current_setting('zentro.user_id',true)"
        sql(f'CREATE POLICY requests_insert ON {name} FOR INSERT WITH CHECK ({write})')
        if table in ['requesttype','request']:
            update=admin if table=='requesttype' else 'public.zentro_request_read(id)'
            sql(f'CREATE POLICY requests_update ON {name} FOR UPDATE USING ({update}) WITH CHECK ({update})')
    sql('''CREATE FUNCTION public.zentro_request_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      RAISE EXCEPTION 'Request snapshots and histories are append-only'; END $$''')
    for table in ['approver','event','typeevent']:
        sql(f'CREATE TRIGGER requests_immutable BEFORE UPDATE OR DELETE ON "EmployeeRequests_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_request_immutable()')
    sql('''CREATE FUNCTION public.zentro_request_approver_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM "EmployeeRequests_request" r JOIN "People_profile" p ON p.membership_id=r.employee_id
        JOIN "People_reportingline" l ON l.employee_id=p.id JOIN core_membership m ON m.id=l.manager_id JOIN auth_user u ON u.id=m.user_id
        WHERE r.id=NEW.request_id AND r.status='draft' AND r.revision=NEW.revision AND l.active AND m.active AND u.is_active
        AND m.id=NEW.manager_id AND m.id<>r.employee_id) THEN RAISE EXCEPTION 'Snapshot requires a currently assigned active reporting manager for this draft revision'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER requests_approver_guard BEFORE INSERT ON "EmployeeRequests_approver" FOR EACH ROW EXECUTE FUNCTION public.zentro_request_approver_guard()')
    sql('''CREATE FUNCTION public.zentro_request_type_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Request type tenant is immutable and version must advance'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER requests_type_guard BEFORE UPDATE ON "EmployeeRequests_requesttype" FOR EACH ROW EXECUTE FUNCTION public.zentro_request_type_guard()')
    sql('''CREATE FUNCTION public.zentro_request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE own boolean; eligible boolean; BEGIN
      PERFORM 1 FROM core_manufacturer WHERE id=NEW.manufacturer_id FOR UPDATE;
      IF length(btrim(NEW.subject))<5 OR length(btrim(NEW.details))<20 THEN RAISE EXCEPTION 'A detailed subject and request are required'; END IF;
      SELECT EXISTS(SELECT 1 FROM core_membership m WHERE m.id=NEW.employee_id AND m.user_id::text=current_setting('zentro.user_id',true)) INTO own;
      IF TG_OP='INSERT' THEN
        IF NEW.status<>'draft' OR NEW.revision<>1 OR NEW.version<>0 OR NEW.type_snapshot<>'{}'::jsonb OR NEW.submitted_at IS NOT NULL OR NEW.decided_at IS NOT NULL
        THEN RAISE EXCEPTION 'New requests must start as an unsigned draft'; END IF;
        RETURN NEW;
      END IF;
      IF (NEW.manufacturer_id,NEW.employee_id,NEW.created_at) IS DISTINCT FROM (OLD.manufacturer_id,OLD.employee_id,OLD.created_at)
        OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Immutable request owner or stale version'; END IF;
      IF OLD.status='draft' THEN
        IF NOT own OR NEW.revision<>OLD.revision OR NEW.status NOT IN ('draft','submitted') THEN RAISE EXCEPTION 'Only the owner may edit or submit a draft'; END IF;
        IF NEW.status='draft' AND (NEW.type_snapshot<>'{}'::jsonb OR NEW.submitted_at IS NOT NULL OR NEW.decided_at IS NOT NULL) THEN RAISE EXCEPTION 'Draft must not contain submission or decision values'; END IF;
        IF NEW.status='submitted' THEN
          IF (to_jsonb(NEW)-ARRAY['status','version','updated_at','type_snapshot','submitted_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','type_snapshot','submitted_at'])
          THEN RAISE EXCEPTION 'Save draft details before submitting'; END IF;
          IF NEW.submitted_at IS NULL OR NOT EXISTS(SELECT 1 FROM "EmployeeRequests_approver" a WHERE a.request_id=NEW.id AND a.revision=NEW.revision)
            OR NOT EXISTS(SELECT 1 FROM "EmployeeRequests_requesttype" t WHERE t.id=NEW.request_type_id AND t.active AND (NOT t.dates_required OR NEW.start_date IS NOT NULL))
            THEN RAISE EXCEPTION 'Submission requires a valid type, required dates and manager snapshot'; END IF;
        END IF;
      ELSIF OLD.status='submitted' THEN
        IF (to_jsonb(NEW)-ARRAY['status','version','updated_at','decided_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','decided_at']) OR NEW.decided_at IS NULL
          THEN RAISE EXCEPTION 'Submitted details and approver revision are frozen'; END IF;
        IF NEW.status='withdrawn' THEN
          IF NOT own THEN RAISE EXCEPTION 'Only the requester can withdraw'; END IF;
        ELSIF NEW.status IN ('approved','rejected') THEN
          SELECT EXISTS(SELECT 1 FROM "EmployeeRequests_approver" a JOIN core_membership m ON m.id=a.manager_id
            JOIN "People_profile" p ON p.membership_id=NEW.employee_id JOIN "People_reportingline" l ON l.employee_id=p.id AND l.manager_id=m.id
            JOIN auth_user u ON u.id=m.user_id WHERE a.request_id=NEW.id AND a.revision=NEW.revision AND m.active AND u.is_active AND l.active
            AND m.user_id::text=current_setting('zentro.user_id',true) AND m.id<>NEW.employee_id) INTO eligible;
          IF NOT eligible THEN RAISE EXCEPTION 'Only an eligible captured reporting manager may decide'; END IF;
        ELSE RAISE EXCEPTION 'Invalid submitted transition'; END IF;
      ELSIF OLD.status IN ('rejected','withdrawn') THEN
        IF NOT own OR NEW.status<>'draft' OR NEW.revision<>OLD.revision+1 OR NEW.type_snapshot<>'{}'::jsonb OR NEW.submitted_at IS NOT NULL OR NEW.decided_at IS NOT NULL
          OR (to_jsonb(NEW)-ARRAY['status','revision','version','updated_at','type_snapshot','submitted_at','decided_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','revision','version','updated_at','type_snapshot','submitted_at','decided_at'])
        THEN RAISE EXCEPTION 'Only the requester may reopen into a new unchanged draft revision'; END IF;
      ELSE RAISE EXCEPTION 'Approved requests are final'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER requests_guard BEFORE INSERT OR UPDATE ON "EmployeeRequests_request" FOR EACH ROW EXECUTE FUNCTION public.zentro_request_guard()')


class Migration(migrations.Migration):
    dependencies=[('EmployeeRequests','0001_initial'),('People','0003_people_security')]
    operations=[migrations.RunPython(enable)]
