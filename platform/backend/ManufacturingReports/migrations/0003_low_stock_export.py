from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    schema_editor.execute('''ALTER TABLE "ManufacturingReports_exportevent" DROP CONSTRAINT reports_export_shape;
      ALTER TABLE "ManufacturingReports_exportevent" ADD CONSTRAINT reports_export_shape
      CHECK(report IN ('stock','ledger','wip','shipping','reorder') AND sha256 ~ '^[0-9a-f]{64}$');''')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingReports','0002_report_export_security')]
    # Retained export audit may contain this report kind; do not erase or rewrite it on reversal.
    operations=[migrations.RunPython(enable)]
