import os
from io import StringIO
from unittest.mock import patch

from django.test import SimpleTestCase

from manufacturer_erp.environment import load_environment


class SingleEnvironmentTests(SimpleTestCase):
    def load(self, *, maintenance=False):
        with StringIO(
                'DATABASE_NAME=local_fixture\n'
                'DATABASE_PASSWORD="fixture#password"\n'
                'DATABASE_ADMIN_USER=fixture_owner\n'
                'DATABASE_ADMIN_PASSWORD=fixture_admin\n') as config:
            load_environment(config, maintenance=maintenance)

    def test_runtime_loads_values_without_admin_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            self.load()
            self.assertEqual(os.environ['DATABASE_NAME'], 'local_fixture')
            self.assertEqual(os.environ['DATABASE_PASSWORD'], 'fixture#password')
            self.assertNotIn('DATABASE_ADMIN_USER', os.environ)
            self.assertNotIn('DATABASE_ADMIN_PASSWORD', os.environ)

    def test_maintenance_loads_explicit_admin_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            self.load(maintenance=True)
            self.assertEqual(os.environ['DATABASE_ADMIN_USER'], 'fixture_owner')
            self.assertEqual(os.environ['DATABASE_ADMIN_PASSWORD'], 'fixture_admin')

    def test_explicit_process_values_take_priority(self):
        with patch.dict(os.environ, {'DATABASE_NAME': 'external_fixture'}, clear=True):
            self.load()
            self.assertEqual(os.environ['DATABASE_NAME'], 'external_fixture')
