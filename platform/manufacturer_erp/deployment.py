"""Validate explicit production configuration without connecting to services."""
from pathlib import Path
from urllib.parse import urlsplit
from django.core.exceptions import ImproperlyConfigured


def production_values(env, base):
    def reject(message):
        raise ImproperlyConfigured(message)

    if env.get('DJANGO_DEBUG') != '0':
        reject('Production requires explicit DJANGO_DEBUG=0.')
    if env.get('ALLOW_LOCAL_PILOT_ACCESS') != '0':
        reject('Production requires explicit ALLOW_LOCAL_PILOT_ACCESS=0.')
    key = env.get('DJANGO_SECRET_KEY', '')
    if len(key) < 50 or len(set(key)) < 5 or key.startswith('django-insecure-') or key == 'local-development-only-do-not-deploy':
        reject('Production requires a private, strong DJANGO_SECRET_KEY; generate and provision it separately.')
    hosts = [part.strip() for part in env.get('DJANGO_ALLOWED_HOSTS', '').split(',') if part.strip()]
    if not hosts or any('*' in host or host.startswith('.') or host in {'localhost','127.0.0.1','testserver','[::1]'} or '/' in host or ':' in host or any(char.isspace() for char in host) for host in hosts):
        reject('Production requires exact public DJANGO_ALLOWED_HOSTS without wildcards, schemes, ports or local development hosts.')
    if not env.get('DATABASE_NAME') or not env.get('DATABASE_HOST') or not env.get('DATABASE_PASSWORD') or env.get('DATABASE_USER', '').lower() in {'','postgres','root'}:
        reject('Production requires explicit PostgreSQL connection settings and a restricted application user.')
    database_user = env['DATABASE_USER']
    if env.get('DATABASE_ADMIN_USER') or env.get('DATABASE_ADMIN_PASSWORD'):
        reject('Do not load maintenance database credentials into the production application process.')
    media = Path(env.get('DJANGO_MEDIA_ROOT', ''))
    static = Path(env.get('DJANGO_STATIC_ROOT', ''))
    if not media.is_absolute() or not static.is_absolute():
        reject('Production requires absolute DJANGO_MEDIA_ROOT and DJANGO_STATIC_ROOT paths.')
    media, static = media.resolve(), static.resolve()
    source_static = (Path(base) / 'static').resolve()
    if Path(base).resolve().is_relative_to(media) or media == static or media.is_relative_to(static) or static.is_relative_to(media) or static == source_static or static.is_relative_to(source_static) or source_static.is_relative_to(static):
        reject('Production static and private media storage must be separate, outside source static files.')
    backend = env.get('EMAIL_BACKEND', '')
    if backend != 'django.core.mail.backends.smtp.EmailBackend' or env.get('IDENTITY_EMAIL_ENABLED') != '1':
        reject('Production email OTP requires the SMTP backend and IDENTITY_EMAIL_ENABLED=1.')
    sender = env.get('DEFAULT_FROM_EMAIL', '')
    if not env.get('EMAIL_HOST') or '@' not in sender or 'localhost' in sender:
        reject('Production requires an SMTP host and configured sender address.')
    tls, ssl = env.get('EMAIL_USE_TLS', '1') == '1', env.get('EMAIL_USE_SSL', '0') == '1'
    if tls == ssl:
        reject('Production SMTP requires exactly one of EMAIL_USE_TLS or EMAIL_USE_SSL.')
    broker = env.get('CELERY_BROKER_URL', '')
    try:
        parsed = urlsplit(broker)
        if parsed.scheme not in {'redis','rediss'} or not parsed.hostname:
            reject('Production requires an explicit Redis CELERY_BROKER_URL.')
    except ValueError:
        reject('Production Redis configuration is invalid.')
    return {
        'DEBUG':False, 'SECRET_KEY':key, 'ALLOWED_HOSTS':hosts,
        'TRUST_PROXY_CLIENT_IP':env.get('DJANGO_TRUST_PROXY_CLIENT_IP') == '1',
        'ALLOW_LOCAL_PILOT_ACCESS':False, 'SESSION_COOKIE_SECURE':True,
        'CSRF_COOKIE_SECURE':True, 'JWT_COOKIE_SECURE':True,
        'SECURE_SSL_REDIRECT':True, 'SECURE_HSTS_SECONDS':3600,
        # Do not commit every subdomain/preload before host ownership/TLS review.
        'SECURE_HSTS_INCLUDE_SUBDOMAINS':False, 'SECURE_HSTS_PRELOAD':False,
        'SECURE_CONTENT_TYPE_NOSNIFF':True, 'SECURE_REFERRER_POLICY':'same-origin',
        'SECURE_PROXY_SSL_HEADER':('HTTP_X_FORWARDED_PROTO','https') if env.get('DJANGO_TRUST_PROXY_SSL_HEADER') == '1' else None,
        'CSRF_TRUSTED_ORIGINS':['https://' + host for host in hosts],
        'STATIC_ROOT':static, 'MEDIA_ROOT':media,
        'DATA_UPLOAD_MAX_MEMORY_SIZE':12 * 1024 * 1024,
        'FILE_UPLOAD_PERMISSIONS':0o600, 'FILE_UPLOAD_DIRECTORY_PERMISSIONS':0o700,
        'STORAGES':{'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
                    'staticfiles':{'BACKEND':'core.storage.ProductionStaticStorage'}},
        'DATABASE_RUNTIME_USER':database_user,
    }
