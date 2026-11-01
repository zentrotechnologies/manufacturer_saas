from django.db import migrations

def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 editor.execute("""CREATE OR REPLACE FUNCTION public.zentro_attendance_corrected(p bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ SELECT EXISTS(SELECT 1 FROM public."Attendance_punch" a JOIN public."People_attendancecorrection" c ON c.manufacturer_id=a.manufacturer_id AND c.employee_id=a.employee_id AND c.arrival_punch_id=a.id WHERE a.id=p AND c.status='approved' AND public.zentro_can_access(a.manufacturer_id)) $$""")
 editor.execute("""CREATE FUNCTION public.zentro_correction_source_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.arrival_punch_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public."Attendance_punch" p WHERE p.id=NEW.arrival_punch_id AND p.employee_id=NEW.employee_id AND p.manufacturer_id=NEW.manufacturer_id AND p.kind='in' AND (p.received_at AT TIME ZONE 'Asia/Kolkata')::date=NEW.work_date) THEN RAISE EXCEPTION 'Correction must reference an original arrival from this employee and work date'; END IF;RETURN NEW;END $$""")
 editor.execute('CREATE TRIGGER hr_correction_source BEFORE INSERT ON "People_attendancecorrection" FOR EACH ROW EXECUTE FUNCTION public.zentro_correction_source_guard()')
class Migration(migrations.Migration):
 dependencies=[('Attendance','0005_approved_correction_sessions'),('People','0006_attendancecorrection_arrival_punch')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
