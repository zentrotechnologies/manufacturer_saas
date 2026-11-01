from django.db import migrations

def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    schema_editor.execute('''ALTER TABLE "ManufacturingReports_exportevent" ENABLE ROW LEVEL SECURITY;
      ALTER TABLE "ManufacturingReports_exportevent" FORCE ROW LEVEL SECURITY;
      ALTER TABLE "ManufacturingReports_exportevent" ADD CONSTRAINT reports_export_shape CHECK(report IN ('stock','ledger','wip','shipping') AND sha256 ~ '^[0-9a-f]{64}$');
      CREATE POLICY reports_export_read ON "ManufacturingReports_exportevent" FOR SELECT USING(public.zentro_can_access(manufacturer_id,true));
      CREATE POLICY reports_export_insert ON "ManufacturingReports_exportevent" FOR INSERT WITH CHECK(public.zentro_can_access(manufacturer_id,true) AND actor_id::text=current_setting('zentro.user_id',true));
      CREATE FUNCTION public.zentro_report_export_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Report export audit is append-only'; END $$;
      CREATE TRIGGER reports_export_immutable BEFORE UPDATE OR DELETE ON "ManufacturingReports_exportevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_report_export_immutable();''')

class Migration(migrations.Migration):
    dependencies=[('ManufacturingReports','0001_initial'),('PlatformAccess','0002_access_security')]
    operations=[migrations.RunPython(enable)]
