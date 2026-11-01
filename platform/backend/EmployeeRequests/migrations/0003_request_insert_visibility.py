from django.db import migrations

def fix(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    # INSERT ... RETURNING must authorize the new row directly; a STABLE helper
    # querying the table still sees the statement's pre-insert snapshot.
    schema_editor.execute('''ALTER POLICY requests_read ON "EmployeeRequests_request" USING (
      public.zentro_can_access(manufacturer_id) AND (
        public.zentro_can_access(manufacturer_id,true)
        OR EXISTS(SELECT 1 FROM core_membership m WHERE m.id=employee_id AND m.user_id::text=current_setting('zentro.user_id',true))
        OR public.zentro_request_read(id)))''')

class Migration(migrations.Migration):
    dependencies=[('EmployeeRequests','0002_request_security')]
    operations=[migrations.RunPython(fix)]
