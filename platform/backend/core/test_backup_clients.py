import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from django.test import SimpleTestCase
from manufacturer_erp.backup_clients import postgres_clients


class PostgresClientTests(SimpleTestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)

    def files(self,directory=None,suffix=''):
        directory=directory or self.root
        directory.mkdir(parents=True,exist_ok=True)
        paths={name:directory/(name+suffix) for name in ['pg_dump','pg_restore']}
        for path in paths.values():path.write_text('synthetic client fixture',encoding='utf-8')
        return paths

    def version(self,args,**kwargs):
        name=Path(args[0]).stem
        self.assertEqual(args[1:],['--version'])
        self.assertNotIn('shell',kwargs)
        return subprocess.CompletedProcess(args,0,stdout=name+' (PostgreSQL) 16.13 (distribution build)',stderr='')

    def test_posix_path_pair_preserves_invocation_paths(self):
        paths=self.files()
        with patch('manufacturer_erp.backup_clients.shutil.which',side_effect=lambda name:str(paths[name])),patch('manufacturer_erp.backup_clients.subprocess.run',side_effect=self.version):
            self.assertEqual(postgres_clients(160013,windows=False),paths)

    def test_explicit_directory_with_spaces_uses_argument_arrays_and_never_path_fallback(self):
        directory=self.root/'client tools';paths=self.files(directory)
        with patch('manufacturer_erp.backup_clients.shutil.which') as lookup,patch('manufacturer_erp.backup_clients.subprocess.run',side_effect=self.version):
            self.assertEqual(postgres_clients(160013,str(directory),windows=False),paths)
            lookup.assert_not_called()
        with self.assertRaisesRegex(RuntimeError,'absolute'):postgres_clients(160013,'relative/bin',windows=False)
        with self.assertRaisesRegex(RuntimeError,'missing'):postgres_clients(160013,str(self.root/'missing'),windows=False)

    def test_windows_standard_installation_fallback_tracks_server_major(self):
        paths=self.files(self.root/'PostgreSQL'/'16'/'bin','.exe')
        with patch.dict('os.environ',{'ProgramFiles':str(self.root)}),patch('manufacturer_erp.backup_clients.shutil.which',return_value=None),patch('manufacturer_erp.backup_clients.subprocess.run',side_effect=self.version):
            self.assertEqual(postgres_clients(160013,windows=True),paths)

    def test_partial_path_pair_is_not_mixed_with_another_installation(self):
        paths=self.files()
        with patch('manufacturer_erp.backup_clients.shutil.which',side_effect=[str(paths['pg_dump']),None]):
            with self.assertRaisesRegex(RuntimeError,'Install matching'):postgres_clients(160013,windows=False)

    def test_older_newer_or_mismatched_clients_fail_before_backup(self):
        self.files()
        for versions in [(15,15),(17,17),(16,17)]:
            outputs=[subprocess.CompletedProcess([],0,stdout=f'{name} (PostgreSQL) {version}.1') for name,version in zip(['pg_dump','pg_restore'],versions)]
            with self.subTest(versions=versions),patch('manufacturer_erp.backup_clients.subprocess.run',side_effect=outputs):
                with self.assertRaisesRegex(RuntimeError,'matching the server major'):postgres_clients(160013,str(self.root),windows=False)

    def test_failed_or_unrecognized_version_checks_do_not_expose_output(self):
        self.files()
        for failure in [subprocess.TimeoutExpired('fixture',15),OSError('private diagnostic')]:
            with patch('manufacturer_erp.backup_clients.subprocess.run',side_effect=failure):
                with self.assertRaisesRegex(RuntimeError,'Cannot validate') as caught:postgres_clients(160013,str(self.root),windows=False)
                self.assertNotIn('private diagnostic',str(caught.exception))
        with patch('manufacturer_erp.backup_clients.subprocess.run',return_value=subprocess.CompletedProcess([],0,stdout='unexpected tool output')):
            with self.assertRaisesRegex(RuntimeError,'matching the server major'):postgres_clients(160013,str(self.root),windows=False)
