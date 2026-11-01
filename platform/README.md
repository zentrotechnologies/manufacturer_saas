# Manufacturing SaaS

Django application for manufacturer workspaces, CRM enquiries and quotations,
sales orders, engineering, production, inventory, delivery, people and accounting.

## Local setup

Run these commands from `platform/` using Python 3.13:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set the private PostgreSQL connection values in `.env`. Use an existing configured
application database, or provision a new empty database and apply the committed
migrations using your maintenance account:

```powershell
python manage.py migrate --settings=manufacturer_erp.maintenance_settings
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

For an existing installation, preserve its `.env`, database and private `media/`.
Never commit these files. Do not run migrations against a database without first
reviewing pending migrations and taking a backup.

## Validation

The maintenance account must be allowed to create a separate test database.

```powershell
python manage.py test --settings=manufacturer_erp.maintenance_settings --noinput
node --test helpers/test_*.cjs
```

Node is only needed for the JavaScript checks. Runtime dependencies and locally
hosted browser libraries are included in `requirements.txt` and `static/platform/`.

## Background workers and production

Optional background email uses Celery and Redis; configure SMTP and the relevant
email feature flags before enabling delivery. Start the worker from `platform/`:

```powershell
celery -A manufacturer_erp worker --loglevel=info
celery -A manufacturer_erp beat --loglevel=info
```

Production uses `manufacturer_erp.production_settings`, which validates explicit
configuration. It requires separately configured PostgreSQL roles, private media,
HTTPS/proxy settings, static collection, and a suitable WSGI/ASGI server. Local
`runserver` setup is not a production deployment. Ubuntu deployment-template
packaging is not included in this repository.

## Repository contents

- `backend/`, `frontend/`: application modules, migrations and regression tests.
- `manufacturer_erp/`: settings, routing and service entry points.
- `templates/`, `static/platform/`: active UI and its browser dependencies.
- `helpers/`: navigation tests and database restore verification.

Development reports, preview screenshots, unused legacy template assets, local
credentials, uploads, backups, and Python environments are excluded from Git.
