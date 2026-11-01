from pathlib import Path
import tempfile
import os
import subprocess
import sys

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from manufacturer_erp.deployment import production_values


class ProductionConfigurationTests(SimpleTestCase):
    def config(self):
        return {'DJANGO_DEBUG':'0','ALLOW_LOCAL_PILOT_ACCESS':'0',
                'DJANGO_SECRET_KEY':'synthetic-validation-fixture-key-0123456789-ABCDEFGHIJKLMNOPQRSTUVWXYZ',
                'DJANGO_ALLOWED_HOSTS':'manufacturing.example.com',
                'DATABASE_NAME':'synthetic','DATABASE_HOST':'127.0.0.1',
                'DATABASE_USER':'restricted_fixture','DATABASE_PASSWORD':'synthetic-fixture',
                'DJANGO_MEDIA_ROOT':str(Path(tempfile.gettempdir())/'private_fixture_media'),
                'DJANGO_STATIC_ROOT':str(Path(tempfile.gettempdir())/'public_fixture_static'),
                'EMAIL_BACKEND':'django.core.mail.backends.smtp.EmailBackend','IDENTITY_EMAIL_ENABLED':'1',
                'EMAIL_HOST':'smtp.example.com','DEFAULT_FROM_EMAIL':'no-reply@example.com',
                'EMAIL_USE_TLS':'1','EMAIL_USE_SSL':'0','CELERY_BROKER_URL':'redis://127.0.0.1:6379/0'}

    def test_secure_profile_and_explicit_proxy_trust(self):
        env=self.config(); settings=production_values(env,Path.cwd())
        for name in ['SESSION_COOKIE_SECURE','CSRF_COOKIE_SECURE','JWT_COOKIE_SECURE','SECURE_SSL_REDIRECT']:
            self.assertTrue(settings[name])
        self.assertFalse(settings['DEBUG']); self.assertFalse(settings['ALLOW_LOCAL_PILOT_ACCESS'])
        self.assertIsNone(settings['SECURE_PROXY_SSL_HEADER'])
        self.assertFalse(settings['TRUST_PROXY_CLIENT_IP'])
        env['DJANGO_TRUST_PROXY_CLIENT_IP']='1'
        self.assertTrue(production_values(env,Path.cwd())['TRUST_PROXY_CLIENT_IP'])
        env['DJANGO_TRUST_PROXY_SSL_HEADER']='1'
        self.assertEqual(production_values(env,Path.cwd())['SECURE_PROXY_SSL_HEADER'],('HTTP_X_FORWARDED_PROTO','https'))

    def test_development_and_incomplete_configurations_fail_closed(self):
        cases=[('DJANGO_DEBUG','1'),('DJANGO_DEBUG',''),('ALLOW_LOCAL_PILOT_ACCESS','1'),
               ('DJANGO_SECRET_KEY','weak'),('DJANGO_SECRET_KEY','django-insecure-'+'x'*70),
               ('DJANGO_ALLOWED_HOSTS','*'),('DJANGO_ALLOWED_HOSTS','localhost'),
               ('DJANGO_ALLOWED_HOSTS','https://manufacturing.example.com'),
               ('DATABASE_USER','postgres'),('DATABASE_PASSWORD',''),('DATABASE_NAME',''),
               ('DATABASE_ADMIN_PASSWORD','synthetic-maintenance'),
               ('EMAIL_BACKEND','django.core.mail.backends.filebased.EmailBackend'),
               ('IDENTITY_EMAIL_ENABLED','0'),('EMAIL_HOST',''),('DEFAULT_FROM_EMAIL','no-reply@localhost'),
               ('EMAIL_USE_SSL','1'),('CELERY_BROKER_URL',''),('CELERY_BROKER_URL','https://example.com'),
               ('DJANGO_MEDIA_ROOT','relative-media'),('DJANGO_STATIC_ROOT','relative-static')]
        for name,value in cases:
            with self.subTest(setting=name):
                env=self.config();env[name]=value
                with self.assertRaises(ImproperlyConfigured): production_values(env,Path.cwd())

    def test_storage_roots_cannot_overlap(self):
        env=self.config();env['DJANGO_STATIC_ROOT']=env['DJANGO_MEDIA_ROOT']
        with self.assertRaises(ImproperlyConfigured): production_values(env,Path.cwd())
        env=self.config();env['DJANGO_MEDIA_ROOT']=str(Path.cwd())
        with self.assertRaises(ImproperlyConfigured): production_values(env,Path.cwd())

    def test_public_static_permissions_are_separate_from_private_uploads(self):
        from core.storage import ProductionStaticStorage
        settings=production_values(self.config(),Path.cwd())
        self.assertEqual(settings['FILE_UPLOAD_PERMISSIONS'],0o600)
        self.assertEqual(settings['FILE_UPLOAD_DIRECTORY_PERMISSIONS'],0o700)
        storage=ProductionStaticStorage(location=self.config()['DJANGO_STATIC_ROOT'])
        self.assertEqual(storage.file_permissions_mode,0o644)
        self.assertEqual(storage.directory_permissions_mode,0o755)

    def test_entry_points_default_to_production_and_fail_closed(self):
        for module in ['manufacturer_erp.wsgi','manufacturer_erp.asgi']:
            with self.subTest(entry=module):
                env=os.environ.copy();env.update(self.config())
                for name in ['DJANGO_SETTINGS_MODULE','DATABASE_ADMIN_USER','DATABASE_ADMIN_PASSWORD']:
                    env.pop(name,None)
                valid=subprocess.run([sys.executable,'-c',f'import {module}'],env=env,capture_output=True,text=True)
                self.assertEqual(valid.returncode,0,'Synthetic valid production entry point failed.')
                env['DJANGO_DEBUG']='1'
                invalid=subprocess.run([sys.executable,'-c',f'import {module}'],env=env,capture_output=True,text=True)
                self.assertNotEqual(invalid.returncode,0)
                self.assertIn('Production requires explicit DJANGO_DEBUG=0',invalid.stderr)
        env=self.config();env['DJANGO_STATIC_ROOT']=str(Path.cwd()/'static')
        with self.assertRaises(ImproperlyConfigured): production_values(env,Path.cwd())
