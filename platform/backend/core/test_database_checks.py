import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase
from core.checks import runtime_database_security


class RuntimeDatabaseCheckTests(SimpleTestCase):
    def inspect(self, flags=(False,False,False,False), missing=False, owner=False, create=False, failure=False, elevated=False):
        connection=MagicMock();connection.vendor='postgresql'
        cursor=connection.cursor.return_value.__enter__.return_value
        required=json.loads(Path(__file__).with_name('rls_required_tables.json').read_text())
        cursor.fetchone.side_effect=[flags,(create,),(elevated,)]
        cursor.fetchall.return_value=[(name,not missing,True,owner,1) for name in required]
        if failure:connection.cursor.side_effect=RuntimeError('synthetic-private-connection-detail')
        with patch('core.checks.connections',{'default':connection}):
            return runtime_database_security(databases=['default'])

    def test_restricted_runtime_passes(self):
        self.assertEqual(self.inspect(),[])

    def test_privileged_runtime_is_rejected(self):
        self.assertIn('core.E002',[e.id for e in self.inspect(flags=(False,True,False,False))])
        self.assertIn('core.E004',[e.id for e in self.inspect(owner=True)])
        self.assertIn('core.E005',[e.id for e in self.inspect(create=True)])
        self.assertIn('core.E007',[e.id for e in self.inspect(elevated=True)])

    def test_disabled_rls_is_rejected(self):
        self.assertIn('core.E003',[e.id for e in self.inspect(missing=True)])

    def test_missing_database_selection_is_not_silent(self):
        self.assertEqual(runtime_database_security()[0].id,'core.W001')

    def test_connection_failures_do_not_expose_private_details(self):
        issues=self.inspect(failure=True)
        self.assertEqual(issues[0].id,'core.E006')
        self.assertNotIn('synthetic-private',issues[0].msg)
