# Isolated dependency upgrade validation

Status: standalone Windows testing environment verified and dependency/startup records promoted. Existing running servers were not restarted. Production readiness remains unproven.

## Standalone promotion — 25 October 2026

Installed official Python 3.13.17 in platform/runtimes/Python313, using the Python Software Foundation Windows installer. Published SHA256 `5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190` matched and Authenticode signature was Valid, signed by Python Software Foundation. Per-user installation used no PATH/file-association/launcher/shortcut changes; old Python and platform/venv remain intact. Installer source: https://www.python.org/downloads/release/python-31317/.

Recreated the 27 application packages plus pip in platform/.venv from the candidate application lock, without audit tooling. Python3.13.17, pip26.2.2, Django5.2.18; pip check and Django check pass. Full PostgreSQL suite passed 249 tests in92.054s, session57064 terminal0 and test database destruction confirmed. Restricted-role manufacturing report/workflow smoke passed with all synthetic records rolled back and original users/hashes retained; no pending models.

External audit tool scanned exactly standalone .venv/Lib/site-packages: 28 packages, zero known advisory findings, exit0; platform/backups/dependency-standalone-audit.json. Same-cluster recovery under standalone Python: platform/backups/restore_rehearsal_20261025_110121/verification.json verified and scratch removed,110tables/793rows/70forced-RLS/two uploaded files. Recovered source executes under this runtime.

Isolated browser on synthetic SQLite/media/cookies passed custom login, manufacturer workspace identity, PNG selection/preview/save/reload, branded company login with saved logo, 13-row report pagination, remote Select2 item filtering and completed production detail/history/material activity. Corrected a garbled branding-description sentence and versioned app.js; JS syntax and actual refreshed text verified. Browser tab26 closed and preview13670 stopped; independent inspection found no preview/test process and no port8001 listener. User server preserved. Screenshots runtime-branding-preview.png and runtime-manufacturer-login-preview.png at workspace root.

Promoted requirements.txt, requirements.lock.txt and README together. Prior files saved under platform/backups/before_runtime_promotion_20261025_110222. Use `.\.venv\Scripts\python.exe manage.py runserver` from platform, after stopping your own old server. No account recreation, reseeding or data migration is needed. Keep runtimes/Python313 while .venv uses it. Historical candidate evidence below remains useful but is superseded by this standalone result.

## Candidate and evidence — 25 October 2026

The existing platform/venv remains unchanged. platform/.venv-security uses the desktop-bundled Python 3.12.14. It is an isolated development environment, not a portable production runtime: its base interpreter lives in the desktop runtime cache. A standalone supported interpreter and fresh Ubuntu validation remain required before production installation.

The eight direct candidate pins are recorded in platform/requirements.candidate.txt. The 27-package application dependency closure is in platform/requirements.candidate.lock.txt; audit tooling is deliberately excluded. Main requirements.txt and requirements.lock.txt still describe the previous environment and have not been promoted.

Candidate direct versions: Django 5.2.18, Django REST Framework 3.18.3, psycopg2-binary 2.9.13, PyJWT 2.15.1, django-environ 0.14.0, Pillow 13.0.0, pypdf 6.21.2 and Celery with Redis 5.6.3.

- Django system check passed; pip check found no broken requirements.
- Full application PostgreSQL suite: 249 tests passed in 137.711 seconds; test database destruction confirmed, session39450 exit0.
- makemigrations --check --dry-run: no changes detected. migrate --plan: no planned operations. No migrations applied during this milestone.
- Actual restricted PostgreSQL-role smoke passed four nonempty manufacturing reports, CSV exports/audit history and employee-read/admin-export permissions using production/packing/delivery fixtures. All synthetic records rolled back; original user identities and password hashes unchanged.
- Initial pip-audit found advisory entries only for bundled pip 25.0.1, including repeated aliases. Updated only candidate pip to 26.2.2. Final pip-audit exit0 reported no known vulnerabilities across 54 installed packages. Evidence: platform/backups/dependency-candidate-audit-final.json. This is a package-advisory result at scan time, not proof of application, OS or deployment security. No findings were suppressed.
- Candidate recovery rehearsal: platform/backups/restore_rehearsal_20261025_102234/verification.json status verified, scratch database removed. Matched database/source/media recovery covered 110 tables, 793 rows, 70 forced-RLS tables and two uploaded files. Recovered application checks executed with the candidate interpreter. This remains a same-cluster local rehearsal, not proof of fresh-host production disaster recovery.

## Historical candidate promotion gates (now resolved locally unless noted)

1. Resolved: standalone official Python3.13.17 installed and verified locally.
2. Resolved for representative desktop checks: login, logo upload/save, navigation, reports and completed production detail verified. Full mobile and manufacturer acceptance still pending.
3. Resolved on Windows: clean application-only environment recreated. Ubuntu dependencies still require separate verification; Windows closure is not a universal lockfile.
4. Resolved: requirements and startup documentation promoted, prior records/environment preserved, no user server restarted.
5. Real Redis, SMTP, production Nginx/Gunicorn/TLS and complete pilot acceptance remain pending independently of this upgrade.

## Sources

- Django support lifecycle: https://www.djangoproject.com/download/#supported-versions — 4.2 is unsupported; 5.2 LTS security support continues through April 2028.
- Django/Python compatibility: https://docs.djangoproject.com/en/5.2/faq/install/ — Python 3.12 is compatible with Django 5.2; use maintained patch versions.
- pip release and security changes: https://pip.pypa.io/en/stable/news/
- pip-audit scope and usage: https://pypi.org/project/pip-audit/
