import io,json,tempfile
from pathlib import Path
from django.conf import settings
from django.core.management import call_command,CommandError
from django.test import SimpleTestCase,RequestFactory,override_settings
from django.http import JsonResponse
from core.proxy import TrustedProxyClientIPMiddleware
from manufacturer_erp.ubuntu_bundle import render_bundle


class UbuntuBundleTests(SimpleTestCase):
    def values(self):return dict(domain='manufacturing.example.invalid',app_root='/opt/zentro/platform',
        static_root='/srv/zentro/static',media_root='/srv/zentro/media',app_user='zentro-app',
        backup_user='zentro-backup',backup_time='03:15')

    def test_rendered_socket_private_media_and_backup_account_boundaries(self):
        files=render_bundle(settings.BASE_DIR,**self.values())
        self.assertEqual(len(files),7)
        web=files['zentro-web.service'];backup=files['zentro-backup.service'];nginx=files['zentro-nginx.conf']
        self.assertIn('unix:/run/zentro-web/gunicorn.sock',web)
        self.assertIn('--umask 7 --workers',web)
        self.assertNotIn('maintenance.env',web)
        self.assertNotIn('maintenance.env',files['zentro-worker.service'])
        self.assertIn('User=zentro-backup',backup);self.assertIn('TimeoutStartSec=infinity',backup)
        self.assertIn('location /media/ { return 404; }',nginx)
        self.assertIn('alias /srv/zentro/static/;',nginx);self.assertNotIn('alias /srv/zentro/media',nginx)
        self.assertIn('proxy_set_header X-Real-IP $remote_addr;',nginx)
        self.assertIn('OnCalendar=*-*-* 03:15:00 Asia/Kolkata',files['zentro-backup.timer'])
        self.assertIn('Persistent=true',files['zentro-backup.timer'])
        self.assertEqual(json.loads(files['review-manifest.json'])['status'],'review_only_not_installed')

    def test_rejects_configuration_injection_or_unreviewed_privileged_accounts(self):
        for changes in [{'domain':'host;include /etc/passwd'}, {'domain':'*.example.com'},
                        {'domain':'https://example.com'}, {'app_root':'/opt/source\nExecStart=bad'},
                        {'app_user':'root'},{'backup_user':'zentro-app'},{'backup_time':'25:00'},
                        {'backup_time':'03:00\nPersistent=false'}]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):render_bundle(settings.BASE_DIR,**{**self.values(),**changes})

    def test_rejects_source_exposure_and_ambiguous_paths(self):
        for changes in [{'static_root':'/opt/zentro'},{'static_root':'/srv/zentro/media/public'},
                        {'media_root':'/srv/zentro/static/private'},{'app_root':'/opt/../etc'},
                        {'app_root':'relative/path'},{'app_root':'/opt//platform'},
                        {'app_root':'/home/zentro/platform'},{'static_root':'/etc/zentro'},
                        {'media_root':'/tmp/private-media'}]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):render_bundle(settings.BASE_DIR,**{**self.values(),**changes})

    def test_command_writes_review_artifacts_once_without_installing(self):
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary)/'review'
            call_command('prepare_ubuntu_bundle',**self.values(),output=str(output),stdout=io.StringIO())
            before={p.name:p.read_bytes() for p in output.iterdir()}
            self.assertEqual(len(before),7)
            with self.assertRaises(CommandError):call_command('prepare_ubuntu_bundle',**self.values(),output=str(output),stdout=io.StringIO())
            self.assertEqual(before,{p.name:p.read_bytes() for p in output.iterdir()})


class ProxyClientIPTests(SimpleTestCase):
    def response(self,**headers):
        request=RequestFactory().get('/',**headers)
        return TrustedProxyClientIPMiddleware(lambda request:JsonResponse({'ip':request.META['REMOTE_ADDR']}))(request)

    @override_settings(TRUST_PROXY_CLIENT_IP=False)
    def test_default_ignores_spoofed_proxy_headers(self):
        response=self.response(REMOTE_ADDR='127.0.0.1',HTTP_X_REAL_IP='203.0.113.9',HTTP_X_FORWARDED_FOR='203.0.113.8')
        self.assertEqual(json.loads(response.content)['ip'],'127.0.0.1')

    @override_settings(TRUST_PROXY_CLIENT_IP=True)
    def test_explicit_trust_normalizes_single_ipv4_and_ipv6_addresses(self):
        for raw,expected in [('203.0.113.9','203.0.113.9'),('2001:DB8:0:0::1','2001:db8::1')]:
            self.assertEqual(json.loads(self.response(REMOTE_ADDR='',HTTP_X_REAL_IP=raw).content)['ip'],expected)

    @override_settings(TRUST_PROXY_CLIENT_IP=True)
    def test_missing_malformed_multi_address_and_scoped_headers_fail_closed(self):
        for value in ['', '203.0.113.1, 203.0.113.2',' 203.0.113.1','example.com','fe80::1%eth0','999.1.1.1']:
            with self.subTest(value=value):self.assertEqual(self.response(HTTP_X_REAL_IP=value).status_code,400)
        self.assertEqual(self.response(HTTP_X_FORWARDED_FOR='203.0.113.1').status_code,400)
