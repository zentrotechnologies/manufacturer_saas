from django.db import migrations

def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 editor.execute('DROP POLICY hr_joining_update ON "People_joining"')
 editor.execute('CREATE POLICY hr_joining_update ON "People_joining" FOR UPDATE USING (public.zentro_can_access(manufacturer_id,true) OR public.zentro_hr_own(manufacturer_id,employee_id)) WITH CHECK (public.zentro_can_access(manufacturer_id,true) OR public.zentro_hr_own(manufacturer_id,employee_id))')
 editor.execute("""CREATE FUNCTION public.zentro_joining_owner_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
 IF NOT public.zentro_can_access(NEW.manufacturer_id,true) AND (NOT public.zentro_hr_own(NEW.manufacturer_id,NEW.employee_id) OR (to_jsonb(NEW)-'version')<>(to_jsonb(OLD)-'version')) THEN RAISE EXCEPTION 'Employee uploads may only advance the joining revision';END IF;RETURN NEW;END $$""")
 editor.execute('CREATE TRIGGER hr_joining_owner_revision BEFORE UPDATE ON "People_joining" FOR EACH ROW EXECUTE FUNCTION public.zentro_joining_owner_revision_guard()')
class Migration(migrations.Migration):
 dependencies=[('People','0008_workforce_audit_scope')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
