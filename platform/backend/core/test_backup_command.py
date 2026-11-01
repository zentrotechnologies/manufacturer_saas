import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, override_settings


class BackupCommandTests(SimpleTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'helpers').mkdir()
        (self.root / 'helpers' / 'verify_restore.py').write_text('# fixture', encoding='utf-8')
        (self.root / 'backups').mkdir()
        self.enterContext(override_settings(BASE_DIR=self.root))
        self.enterContext(patch.dict('os.environ', DJANGO_SETTINGS_MODULE='manufacturer_erp.maintenance_settings'))

    def run_backup(self):
        call_command('backup_platform', stdout=io.StringIO())

    def test_normal_web_settings_are_rejected(self):
        with patch.dict('os.environ', DJANGO_SETTINGS_MODULE='manufacturer_erp.settings'), patch('core.management.commands.backup_platform.subprocess.run') as run:
            with self.assertRaises(CommandError):
                self.run_backup()
            run.assert_not_called()

    def test_existing_lock_is_never_stolen(self):
        lock = self.root / 'backups' / '.scheduled-backup-lock'
        lock.mkdir()
        with patch('core.management.commands.backup_platform.subprocess.run') as run:
            with self.assertRaises(CommandError):
                self.run_backup()
            run.assert_not_called()
        self.assertTrue(lock.exists())

    def test_failed_recovery_reports_failure_and_releases_own_lock(self):
        with patch('core.management.commands.backup_platform.subprocess.run') as run:
            run.return_value.returncode = 1
            run.return_value.stdout = 'private fixture diagnostics'
            run.return_value.stderr = ''
            with self.assertRaises(CommandError):
                self.run_backup()
        state = json.loads((self.root / 'backups' / 'scheduled-backup-status.json').read_text())
        self.assertEqual(state['status'], 'failed')
        self.assertFalse((self.root / 'backups' / '.scheduled-backup-lock').exists())

    def test_verified_recovery_records_terminal_success(self):
        with patch('core.management.commands.backup_platform.subprocess.run') as run:
            run.return_value.returncode = 0
            self.run_backup()
        state = json.loads((self.root / 'backups' / 'scheduled-backup-status.json').read_text())
        self.assertEqual(state['status'], 'verified')
        self.assertIn('finished_at', state)
        self.assertFalse((self.root / 'backups' / '.scheduled-backup-lock').exists())

    def test_fresh_recovered_source_creates_missing_backup_directory(self):
        (self.root/'backups').rmdir()  # Empty, test-owned directory only.
        with patch('core.management.commands.backup_platform.subprocess.run') as run:
            run.return_value.returncode=0
            self.run_backup()
        self.assertTrue((self.root/'backups').is_dir())
        state=json.loads((self.root/'backups'/'scheduled-backup-status.json').read_text())
        self.assertEqual(state['status'],'verified')

    def test_file_at_backup_path_refuses_to_start(self):
        (self.root/'backups').rmdir()
        (self.root/'backups').write_text('synthetic user file',encoding='utf-8')
        with patch('core.management.commands.backup_platform.subprocess.run') as run:
            with self.assertRaises(CommandError):self.run_backup()
            run.assert_not_called()
        self.assertEqual((self.root/'backups').read_text(),'synthetic user file')

    def test_redirected_backup_directory_refuses_to_start(self):
        with patch('manufacturer_erp.backup_paths.Path.is_symlink',return_value=True),patch('core.management.commands.backup_platform.subprocess.run') as run:
            with self.assertRaises(CommandError):self.run_backup()
            run.assert_not_called()
