from django.db import migrations

def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 editor.execute("""CREATE FUNCTION public.zentro_attendance_corrected(p bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ SELECT EXISTS(SELECT 1 FROM public."Attendance_punch" a JOIN public."People_attendancecorrection" c ON c.manufacturer_id=a.manufacturer_id AND c.employee_id=a.employee_id AND c.work_date=(a.received_at AT TIME ZONE 'Asia/Kolkata')::date WHERE a.id=p AND c.status='approved' AND public.zentro_can_access(a.manufacturer_id)) $$""")
 with editor.connection.cursor() as cursor:
  cursor.execute("SELECT pg_get_functiondef('public.zentro_attendance_punch_guard()'::regprocedure)");definition=cursor.fetchone()[0]
  original="IF previous.kind='in' THEN";replacement="IF previous.kind='in' AND NOT public.zentro_attendance_corrected(previous.id) THEN"
  if original not in definition:raise RuntimeError('Unexpected attendance guard; migration stopped.')
  definition=definition.replace(original,replacement).replace("IF previous.id IS NULL OR previous.kind<>'in' OR NEW.session<>","IF previous.id IS NULL OR previous.kind<>'in' OR public.zentro_attendance_corrected(previous.id) OR NEW.session<>")
 editor.execute(definition)
class Migration(migrations.Migration):
 dependencies=[('Attendance','0004_punch_security'),('People','0005_workforce_security')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
