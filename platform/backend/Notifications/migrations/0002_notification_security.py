from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,column,target in [('preference','recipient','core_membership'),('preferenceevent','recipient','core_membership'),
        ('notice','recipient','core_membership'),('notice','request_event','"EmployeeRequests_event"'),('delivery','notice','"Notifications_notice"')]:
        sql(f'ALTER TABLE "Notifications_{table}" ADD CONSTRAINT notifications_{table}_{column}_tenant FOREIGN KEY({column}_id,manufacturer_id) REFERENCES {target}(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    # Delivery/attempt also require tenant-safe references.
    sql('ALTER TABLE "Notifications_delivery" ADD CONSTRAINT notifications_delivery_tenant UNIQUE(id,manufacturer_id)')
    sql('ALTER TABLE "Notifications_attempt" ADD CONSTRAINT notifications_attempt_delivery_tenant FOREIGN KEY(delivery_id,manufacturer_id) REFERENCES "Notifications_delivery"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    worker="current_setting('zentro.notification_worker',true)='on'"
    own="public.zentro_can_access(manufacturer_id) AND EXISTS(SELECT 1 FROM core_membership m WHERE m.id=recipient_id AND m.user_id::text=current_setting('zentro.user_id',true))"
    for table in ['preference','preferenceevent','notice','delivery','attempt']:
        name=f'"Notifications_{table}"';sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {name} FORCE ROW LEVEL SECURITY')
        if table in ['preference','preferenceevent']:read=f'({worker}) OR ({own})'
        elif table=='notice':read=f'({worker}) OR ({own}) OR public.zentro_can_access(manufacturer_id,true)'
        elif table=='delivery':read=f'({worker}) OR EXISTS(SELECT 1 FROM "Notifications_notice" n WHERE n.id=notice_id)'
        else:read=f'({worker}) OR EXISTS(SELECT 1 FROM "Notifications_delivery" d WHERE d.id=delivery_id)'
        sql(f'CREATE POLICY notifications_read ON {name} FOR SELECT USING ({read})')
        if table in ['preference','preferenceevent']:write=own
        elif table in ['notice','delivery']:write=f"({worker}) AND public.zentro_can_access(manufacturer_id)"
        else:write=f"({worker}) OR (public.zentro_can_access(manufacturer_id,true) AND actor_id::text=current_setting('zentro.user_id',true) AND action='manual_retry')"
        sql(f'CREATE POLICY notifications_insert ON {name} FOR INSERT WITH CHECK ({write})')
        if table in ['preference','notice']:update=own
        elif table=='delivery':update=f'({worker}) OR public.zentro_can_access(manufacturer_id,true)'
        else:continue
        sql(f'CREATE POLICY notifications_update ON {name} FOR UPDATE USING ({update}) WITH CHECK ({update})')
    sql('''CREATE FUNCTION public.zentro_notification_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      RAISE EXCEPTION 'Notification histories are append-only'; END $$''')
    for table in ['attempt','preferenceevent']:
        sql(f'CREATE TRIGGER notifications_immutable BEFORE UPDATE OR DELETE ON "Notifications_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_notification_immutable()')
    sql('''CREATE FUNCTION public.zentro_notice_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='UPDATE' THEN
        IF (to_jsonb(NEW)-'read_at') IS DISTINCT FROM (to_jsonb(OLD)-'read_at') OR NEW.read_at IS NULL OR OLD.read_at IS NOT NULL
        THEN RAISE EXCEPTION 'Notice content is immutable; read acknowledgement is one-way'; END IF;
      ELSE
        IF NEW.read_at IS NOT NULL OR NOT EXISTS(SELECT 1 FROM "EmployeeRequests_event" e JOIN "EmployeeRequests_request" r ON r.id=e.request_id
          JOIN core_membership m ON m.id=NEW.recipient_id WHERE e.id=NEW.request_event_id AND e.actor_id::text=current_setting('zentro.user_id',true)
          AND e.action IN ('submit','approve','reject','withdraw') AND m.user_id<>e.actor_id AND e.revision=r.revision
          AND (EXISTS(SELECT 1 FROM "EmployeeRequests_approver" a WHERE a.request_id=r.id AND a.revision=e.revision AND a.manager_id=m.id)
            OR (e.action<>'submit' AND m.id=r.employee_id))) THEN RAISE EXCEPTION 'Notification requires an authentic source event and recipient'; END IF;
      END IF; RETURN NEW; END $$''')
    sql('CREATE TRIGGER notifications_notice_guard BEFORE INSERT OR UPDATE ON "Notifications_notice" FOR EACH ROW EXECUTE FUNCTION public.zentro_notice_guard()')
    sql('''CREATE FUNCTION public.zentro_notification_preference_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF (NEW.manufacturer_id,NEW.recipient_id) IS DISTINCT FROM (OLD.manufacturer_id,OLD.recipient_id) OR NEW.version<>OLD.version+1
      THEN RAISE EXCEPTION 'Preference owner is immutable and version must advance'; END IF; RETURN NEW; END $$''')
    sql('CREATE TRIGGER notifications_preference_guard BEFORE UPDATE ON "Notifications_preference" FOR EACH ROW EXECUTE FUNCTION public.zentro_notification_preference_guard()')
    sql('''CREATE FUNCTION public.zentro_notification_delivery_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.status<>'pending' OR NEW.attempts<>0 OR NEW.cycle_attempts<>0 OR NEW.version<>0 THEN RAISE EXCEPTION 'New delivery must start pending'; END IF;
      ELSE
        IF (NEW.manufacturer_id,NEW.notice_id,NEW.address,NEW.created_at) IS DISTINCT FROM (OLD.manufacturer_id,OLD.notice_id,OLD.address,OLD.created_at)
          OR NEW.version<>OLD.version+1 OR NEW.attempts<OLD.attempts OR NEW.attempts>OLD.attempts+1
          THEN RAISE EXCEPTION 'Delivery identity is frozen and counters/version must advance safely'; END IF;
        IF current_setting('zentro.notification_worker',true) IS DISTINCT FROM 'on' THEN
          IF OLD.status NOT IN ('failed','uncertain','skipped') OR NEW.status<>'pending' OR NEW.cycle_attempts<>0 OR NEW.attempts<>OLD.attempts
            THEN RAISE EXCEPTION 'Only a worker may process delivery; admins may explicitly retry an unsuccessful delivery'; END IF;
        ELSIF NOT ((OLD.status='pending' AND NEW.status='processing') OR (OLD.status='processing' AND NEW.status IN ('pending','sent','local_saved','failed','skipped','uncertain')))
          THEN RAISE EXCEPTION 'Invalid delivery transition'; END IF;
      END IF; RETURN NEW; END $$''')
    sql('CREATE TRIGGER notifications_delivery_guard BEFORE INSERT OR UPDATE ON "Notifications_delivery" FOR EACH ROW EXECUTE FUNCTION public.zentro_notification_delivery_guard()')


class Migration(migrations.Migration):
    dependencies=[('Notifications','0001_initial'),('EmployeeRequests','0004_event_requests_event_tenant')]
    operations=[migrations.RunPython(enable)]
