from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase
from manufacturer_erp.backup_model_state import applied_file_columns


class AppliedBackupModelTests(SimpleTestCase):
    def test_pre_evidence_migration_backup_does_not_query_future_file_table(self):
        loader=MigrationLoader(None)
        applied=loader.graph.forwards_plan(('Accounting','0004_journal_security'))
        columns,pending=applied_file_columns(applied)
        self.assertIn(('core_manufacturer','logo'),columns)
        self.assertNotIn(('Accounting_evidence','file'),columns)
        self.assertIn(('Accounting','0005_evidence_evidencewithdrawal_and_more'),pending)

    def test_applied_evidence_file_field_is_included(self):
        loader=MigrationLoader(None)
        columns,pending=applied_file_columns(loader.graph.nodes)
        self.assertIn(('Accounting_evidence','file'),columns)
        self.assertEqual(pending,[])
