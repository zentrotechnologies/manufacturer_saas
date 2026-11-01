from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('ALTER TABLE "Attendance_workplaceevent" ADD CONSTRAINT attendance_event_site_tenant FOREIGN KEY (workplace_id,manufacturer_id) REFERENCES "Attendance_workplace"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for table in ['workplace','workplaceevent']:
        name=f'"Attendance_{table}"'
        admin='public.zentro_can_access(manufacturer_id,true)'
        read=admin if table=='workplaceevent' else f'public.zentro_can_access(manufacturer_id) AND (active OR {admin})'
        sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {name} FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY attendance_read ON {name} FOR SELECT USING ({read})')
        sql(f'CREATE POLICY attendance_insert ON {name} FOR INSERT WITH CHECK ({admin})')
        if table=='workplace':sql(f'CREATE POLICY attendance_update ON {name} FOR UPDATE USING ({admin}) WITH CHECK ({admin})')
    sql('''CREATE FUNCTION public.zentro_workplace_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Deactivate workplaces; retain their history'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      IF length(btrim(NEW.name))<3 OR length(btrim(NEW.address))<1 THEN RAISE EXCEPTION 'Workplace name and address required'; END IF;
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 THEN RAISE EXCEPTION 'New workplace starts at version zero'; END IF;
      ELSIF NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.version<>OLD.version+1 THEN
        RAISE EXCEPTION 'Workplace tenant is permanent and version must advance';
      END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER attendance_workplace_guard BEFORE INSERT OR UPDATE OR DELETE ON "Attendance_workplace" FOR EACH ROW EXECUTE FUNCTION public.zentro_workplace_guard()')
    sql('''CREATE FUNCTION public.zentro_workplace_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE site public."Attendance_workplace"; expected jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Workplace history is append-only'; END IF;
      IF NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true) OR length(btrim(NEW.reason))<10 THEN RAISE EXCEPTION 'Workplace audit actor and reason required'; END IF;
      SELECT * INTO site FROM public."Attendance_workplace" WHERE id=NEW.workplace_id AND manufacturer_id=NEW.manufacturer_id;
      IF NOT FOUND OR site.version<>NEW.version THEN RAISE EXCEPTION 'Workplace audit must match current tenant/version'; END IF;
      expected=jsonb_build_object('id',site.id,'name',site.name,'address',site.address,'active',site.active,'version',site.version,
        'latitude',site.latitude::text,'longitude',site.longitude::text,'radius_metres',site.radius_metres::text,'maximum_accuracy_metres',site.maximum_accuracy_metres::text);
      IF NEW.snapshot<>expected THEN RAISE EXCEPTION 'Workplace audit must capture exact configured geometry'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER attendance_workplace_event_guard BEFORE INSERT OR UPDATE OR DELETE ON "Attendance_workplaceevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_workplace_event_guard()')
    sql('''CREATE FUNCTION public.zentro_workplace_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM public."Attendance_workplaceevent" e WHERE e.workplace_id=NEW.id AND e.version=NEW.version AND e.manufacturer_id=NEW.manufacturer_id)
      THEN RAISE EXCEPTION 'Every workplace revision requires an exact audit snapshot'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE CONSTRAINT TRIGGER attendance_workplace_audit_required AFTER INSERT OR UPDATE ON "Attendance_workplace" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_workplace_audit_required()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON "Attendance_workplace" TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON "Attendance_workplaceevent" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Attendance_workplace_id_seq","Attendance_workplaceevent_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Attendance','0001_initial'),('core','0003_business_rls')]
    operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
