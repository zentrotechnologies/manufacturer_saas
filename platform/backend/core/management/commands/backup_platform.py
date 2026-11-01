"""Unattended local backup/recovery entry point; never run in a web worker."""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from manufacturer_erp.backup_paths import private_backup_root,BackupPathError


class Command(BaseCommand):
    help = 'Create and verify a matched local backup with scratch-only recovery; retain all previous backups.'
    requires_system_checks = []

    def handle(self, *args, **options):
        if os.environ.get('DJANGO_SETTINGS_MODULE') != 'manufacturer_erp.maintenance_settings':
            raise CommandError('Use maintenance settings for backup verification; never grant maintenance credentials to web or Celery workers.')
        root = Path(settings.BASE_DIR).resolve()
        script = root / 'helpers' / 'verify_restore.py'
        if not script.is_file():
            raise CommandError('Verified recovery helper is missing; no backup started.')
        try:
            backup_root=private_backup_root(root)
        except BackupPathError as error:
            raise CommandError(str(error)) from None
        lock = backup_root / '.scheduled-backup-lock'
        try:
            lock.mkdir()
        except FileExistsError:
            raise CommandError('Another backup may be running. Inspect the existing lock and process before retrying; locks are never automatically stolen.')
        started = datetime.now(timezone.utc).isoformat()
        status = {'status': 'running', 'started_at': started, 'pid': os.getpid()}
        state_file = backup_root / 'scheduled-backup-status.json'

        def save_status():
            temporary = state_file.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(status, indent=2), encoding='utf-8')
            temporary.replace(state_file)

        try:
            (lock / 'owner.json').write_text(json.dumps(status), encoding='utf-8')
            save_status()
            # Wait for completion: forcibly killing pg_dump/recovery can strand a
            # scratch database. A scheduler must not impose a short kill timeout.
            process = subprocess.run([sys.executable, str(script)], cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace')
            status.update(status='verified' if process.returncode == 0 else 'failed', returncode=process.returncode)
            if process.returncode:
                (backup_root / 'scheduled-backup-private-diagnostics.txt').write_text(process.stdout + '\n' + process.stderr, encoding='utf-8')
                raise CommandError('Backup verification failed. Inspect private backup diagnostics locally; no previous backups were removed.')
            self.stdout.write(self.style.SUCCESS('Matched local backup and scratch recovery verified. Previous backups retained.'))
        except BaseException:
            if status['status'] == 'running':
                status['status'] = 'failed'
            raise
        finally:
            status['finished_at'] = datetime.now(timezone.utc).isoformat()
            try:
                save_status()
            finally:
                owner = lock / 'owner.json'
                if owner.exists():
                    owner.unlink()
                lock.rmdir()
