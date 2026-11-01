from django.db import migrations

def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 sql=editor.execute
 sql("""CREATE FUNCTION public.zentro_hr_history_access(t bigint,k text,r bigint) RETURNS boolean LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ DECLARE e bigint;BEGIN
 IF NOT public.zentro_can_access(t) THEN RETURN false;END IF;
 IF public.zentro_can_access(t,true) THEN RETURN true;END IF;
 IF k='joining' THEN SELECT employee_id INTO e FROM public."People_joining" WHERE id=r AND manufacturer_id=t;
 ELSIF k='documents' THEN SELECT j.employee_id INTO e FROM public."People_joiningfile" f JOIN public."People_joining" j ON j.id=f.joining_id WHERE f.id=r AND f.manufacturer_id=t;
 ELSIF k='corrections' THEN SELECT employee_id INTO e FROM public."People_attendancecorrection" WHERE id=r AND manufacturer_id=t;RETURN public.zentro_hr_own(t,e) OR public.zentro_hr_manager(t,e);
 ELSE RETURN false;END IF;
 RETURN public.zentro_hr_own(t,e);END $$""")
 sql('DROP POLICY hr_hrevent_read ON "People_hrevent"')
 sql('CREATE POLICY hr_hrevent_read ON "People_hrevent" FOR SELECT USING (public.zentro_hr_history_access(manufacturer_id,kind,record_id))')
 sql('DROP POLICY hr_hrevent_insert ON "People_hrevent"')
 sql('CREATE POLICY hr_hrevent_insert ON "People_hrevent" FOR INSERT WITH CHECK (public.zentro_hr_history_access(manufacturer_id,kind,record_id))')
 sql("""CREATE FUNCTION public.zentro_hr_event_source_guard() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE table_name text; tenant bigint; revision bigint;BEGIN
 table_name=CASE NEW.kind WHEN 'joining' THEN 'People_joining' WHEN 'documents' THEN 'People_joiningfile' WHEN 'corrections' THEN 'People_attendancecorrection' WHEN 'policies' THEN 'People_payrollpolicy' WHEN 'payroll' THEN 'People_payrollrun' WHEN 'entries' THEN 'People_payrollentry' ELSE NULL END;
 IF table_name IS NULL THEN RAISE EXCEPTION 'Unknown HR audit source';END IF;
 EXECUTE format('SELECT manufacturer_id,version FROM public.%%I WHERE id=$1',table_name) INTO tenant,revision USING NEW.record_id;
 IF tenant IS NULL OR tenant<>NEW.manufacturer_id OR (NEW.snapshot->>'id')::bigint<>NEW.record_id OR (NEW.snapshot->>'version')::bigint<>revision OR length(NEW.reason)<10 THEN RAISE EXCEPTION 'HR history requires its exact tenant/source revision and reason';END IF;
 RETURN NEW;END $$""")
 sql('CREATE TRIGGER hr_event_source BEFORE INSERT ON "People_hrevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_hr_event_source_guard()')
 sql('DROP POLICY hr_payrollentry_read ON "People_payrollentry"')
 sql('CREATE POLICY hr_payrollentry_read ON "People_payrollentry" FOR SELECT USING (public.zentro_can_access(manufacturer_id,true) OR (included AND public.zentro_hr_payslip(manufacturer_id,run_id,employee_id)))')
class Migration(migrations.Migration):
 dependencies=[('People','0007_payrollentry_included'),('Attendance','0006_correction_exact_session')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
