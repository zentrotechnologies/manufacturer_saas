from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('ALTER TABLE "Attendance_punch" ADD CONSTRAINT attendance_punch_employee_tenant FOREIGN KEY (employee_id,manufacturer_id) REFERENCES core_membership(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Attendance_punch" ADD CONSTRAINT attendance_punch_workplace_tenant FOREIGN KEY (workplace_id,manufacturer_id) REFERENCES "Attendance_workplace"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Attendance_punch" ENABLE ROW LEVEL SECURITY')
    sql('ALTER TABLE "Attendance_punch" FORCE ROW LEVEL SECURITY')
    own="EXISTS(SELECT 1 FROM core_membership m WHERE m.id=employee_id AND m.user_id::text=current_setting('zentro.user_id',true))"
    sql(f"CREATE POLICY attendance_punch_read ON \"Attendance_punch\" FOR SELECT USING (public.zentro_can_access(manufacturer_id) AND (public.zentro_can_access(manufacturer_id,true) OR {own}))")
    sql(f'CREATE POLICY attendance_punch_insert ON "Attendance_punch" FOR INSERT WITH CHECK (public.zentro_can_access(manufacturer_id) AND {own})')
    sql('''CREATE FUNCTION public.zentro_attendance_punch_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE previous public."Attendance_punch"; site public."Attendance_workplace"; expected jsonb;
        centre_lat double precision; centre_lon double precision; distance double precision; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Attendance records are append-only'; END IF;
      PERFORM pg_advisory_xact_lock(hashtextextended('attendance:'||NEW.employee_id::text,0));
      IF NOT public.zentro_can_access(NEW.manufacturer_id) OR NOT EXISTS(SELECT 1 FROM public.core_membership m WHERE m.id=NEW.employee_id AND m.manufacturer_id=NEW.manufacturer_id AND m.active AND m.user_id::text=current_setting('zentro.user_id',true))
      THEN RAISE EXCEPTION 'Employees may record only their own attendance'; END IF;
      SELECT * INTO previous FROM public."Attendance_punch" WHERE employee_id=NEW.employee_id ORDER BY id DESC LIMIT 1;
      IF NEW.kind='in' THEN
        IF previous.kind='in' THEN RAISE EXCEPTION 'An attendance session is already open'; END IF;
        PERFORM pg_advisory_xact_lock(hashtextextended('attendance-site:'||NEW.workplace_id::text,0));
        SELECT * INTO site FROM public."Attendance_workplace" WHERE id=NEW.workplace_id AND manufacturer_id=NEW.manufacturer_id AND active;
        IF NOT FOUND THEN RAISE EXCEPTION 'An active tenant workplace is required'; END IF;
        expected=jsonb_build_object('id',site.id,'name',site.name,'address',site.address,'active',site.active,'version',site.version,
          'latitude',site.latitude::text,'longitude',site.longitude::text,'radius_metres',site.radius_metres::text,'maximum_accuracy_metres',site.maximum_accuracy_metres::text);
      ELSIF NEW.kind='out' THEN
        IF previous.id IS NULL OR previous.kind<>'in' OR NEW.session<>previous.session OR NEW.workplace_id<>previous.workplace_id THEN RAISE EXCEPTION 'Clock-out requires the current open session and original workplace'; END IF;
        expected=previous.workplace_snapshot;
      ELSE RAISE EXCEPTION 'Choose clock-in or clock-out'; END IF;
      IF NEW.workplace_snapshot<>expected OR NEW.request_hash!~'^[0-9a-f]{64}$' THEN RAISE EXCEPTION 'Exact workplace snapshot and request fingerprint required'; END IF;
      NEW.received_at=clock_timestamp();
      IF NEW.captured_at<NEW.received_at-interval '120 seconds' OR NEW.captured_at>NEW.received_at+interval '15 seconds' THEN RAISE EXCEPTION 'GPS evidence must be fresh'; END IF;
      centre_lat=(expected->>'latitude')::double precision; centre_lon=(expected->>'longitude')::double precision;
      distance=6371008.8*2*asin(sqrt(greatest(0,least(1,
        power(sin(radians(NEW.latitude::double precision-centre_lat)/2),2)+cos(radians(NEW.latitude::double precision))*cos(radians(centre_lat))*power(sin(radians(NEW.longitude::double precision-centre_lon)/2),2)))));
      IF NEW.accuracy_metres>(expected->>'maximum_accuracy_metres')::numeric OR distance+NEW.accuracy_metres>(expected->>'radius_metres')::double precision THEN RAISE EXCEPTION 'GPS position/uncertainty outside configured workplace'; END IF;
      NEW.distance_metres=round(distance::numeric,3);
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER attendance_punch_guard BEFORE INSERT OR UPDATE OR DELETE ON "Attendance_punch" FOR EACH ROW EXECUTE FUNCTION public.zentro_attendance_punch_guard()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT ON "Attendance_punch" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Attendance_punch_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Attendance','0003_punch')]
    operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
