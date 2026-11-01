# Explicit production configuration

Production entry points now default to manufacturer_erp.production_settings: WSGI, ASGI and bare Celery application imports. A production process refuses development debug/pilot defaults, weak or missing signing keys, wildcard/local hosts, incomplete PostgreSQL credentials, maintenance credentials in the web environment, overlapping storage, local file-email delivery, disabled email OTP, invalid SMTP TLS/SSL combinations and missing Redis configuration.

This is configuration validation, not proof that external services work or that a named database role actually lacks superuser/BYPASSRLS. Validate real database role flags/RLS, SMTP acceptance/delivery, Redis workers, TLS and host access before production. No production host, account, credentials or domain was configured in this milestone.

## Local testing stays explicit

Existing manage.py runserver/check/test commands retain their ordinary development or maintenance settings. The working .env is unchanged. For intentional local Celery tests, explicitly select development settings rather than relying on an implicit server default:

```powershell
$env:DJANGO_SETTINGS_MODULE='manufacturer_erp.settings'
.\.venv\Scripts\celery.exe -A manufacturer_erp worker -Q manufacturer_notifications --loglevel=WARNING
```

This command still requires a real local Redis service; one has not been installed/verified here. Do not run maintenance settings in web/Celery processes. Remove this shell override before production commands. Management-command backup/testing maintenance credentials remain separate.

## Deployment preparation

platform/production.env.example lists required variables with blank credentials. Provision actual secrets in a private service-manager environment file, not in source control or command-line arguments. Production must explicitly use DJANGO_DEBUG=0 and ALLOW_LOCAL_PILOT_ACCESS=0. Configure real manufacturer subscription periods; development-only pilots no longer authorize access under this profile. Preserve/migrate the existing private uploads when choosing DJANGO_MEDIA_ROOT.

Use separate absolute paths for collected public static files and private media. Production uploads default to0600 files/0700 directories. ProductionStaticStorage uses0644/0755 for public collected assets so Nginx can read them without exposing uploaded documents. Never alias the private media, source, .env or backups directories through Nginx. Protected application file endpoints retain their access checks.

TLS redirection and secure session/CSRF/JWT cookies are enabled. Only set DJANGO_TRUST_PROXY_SSL_HEADER=1 when the trusted reverse proxy strips client-supplied forwarding headers, sets X-Forwarded-Proto itself and the application listener is isolated from public access. Otherwise leave proxy-header trust disabled. HSTS starts at3600 seconds; includeSubDomains/preload remain off until domain ownership and HTTPS coverage are confirmed. Those options are not silently assumed safe for all manufacturer domains.

Before release, run with the private production environment loaded:

```text
python manage.py check --deploy --database default --settings=manufacturer_erp.production_settings
python manage.py collectstatic --noinput --settings=manufacturer_erp.production_settings
```

Do not start production with runserver. Gunicorn/Nginx/system-service installation, configuration validation, TLS, real Redis/SMTP, scheduled/off-host backups and pilot acceptance are still pending.

## Local evidence — 25 October 2026

Five focused tests passed in4.595s, including secure settings,21 invalid-config subcases, overlapping storage, public/private permission separation and subprocess WSGI/ASGI startup. Entry points accept synthetic complete configuration without opening external connections, and reject debug-enabled startup. A startup probe exposed Celery package initialization selecting development settings first; corrected its default and proved fail-closed behavior.

Django production check with synthetic variables exited0 with exactly security.W005 and security.W021 warnings for the deliberately uncommitted HSTS domain/preload options. No warnings were suppressed. This is not a clean production deployment signoff. Local development system check passed. Full combined PostgreSQL suite passed259tests in88.758s; session65966 exited0 and test database destruction confirmed.

Source: [Django5.2 deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/).

The new database deployment gate also inspects actual runtime flags, role memberships, ownership, public-schema creation and the73-table forced-RLS baseline when --database default is supplied. Omitting it now adds core.W001; the earlier two-warning synthetic profile check did not inspect a database. See DATABASE_DEPLOYMENT_GATE.md for verified local results and scope limits.


## Renderable Ubuntu review package

prepare_ubuntu_bundle now generates Nginx/Gunicorn/Celery/backup service and timer review artifacts without installation or publication. See platform/deploy/ubuntu/README.md for required arguments, UID/environment/file boundaries and native target-host acceptance. The reviewed sample uses an .invalid domain and an example time only.

Production now has an opt-in DJANGO_TRUST_PROXY_CLIENT_IP setting, disabled by default. Enable only for the protected Unix socket after Nginx is verified to overwrite X-Real-IP with its actual client address. This preserves separate authentication rate keys behind the proxy. Missing/invalid trusted headers are rejected; untrusted forwarded headers remain ignored. It does not bypass tenant or subscription checks. Real proxy/header spoofing acceptance on Ubuntu remains outstanding.
