# Manufacturing platform development baseline

Operator: ZentroTechnologies LLP. Initial manufacturers: Barge Cranes and Aircare.

Manufacturing document uploads use shared rollback-tracked private-file writes;
failed attachment/audit saves preserve prior files and remove the newly written file.
See ../PRIVATE_UPLOAD_TRANSACTION_GUIDE.md for coverage and verification limits.

Accounting setup is available to manufacturer administrators at /accounting/: INR
books, April–March financial years, chart of accounts and retained revision history.
Balanced manual drafts are available at /journals/ with retained line revisions
and safe save retries. Saved drafts also support private validated evidence uploads,
integrity-checked downloads and retained withdrawals; see ../ACCOUNTING_EVIDENCE_GUIDE.md.
Saved revisions have a branded read-only print preview; see ../JOURNAL_PRINT_GUIDE.md.
Explicit administrator review policies and saved-source approve/reject/withdraw
workflows are available at /accounting-reviews/. Pending/approved reviews freeze
drafts and evidence. No real review policy or assignment is seeded. Approval
does not post money; ledger balances and posting remain under development.
See ../ACCOUNTING_REVIEW_GUIDE.md for behavior and current verification limits.
Immutable ledger/reversal storage guards are now present, with runtime read only.
Posting services/APIs/UI and permissions are not enabled or complete; see ../ACCOUNTING_LEDGER_FOUNDATION.md for the exact boundary.
See ../ACCOUNTING_JOURNAL_GUIDE.md and
../ACCOUNTING_IMPLEMENTATION.md for the tested scope and pending accountant inputs.

Workplace/GPS boundary configuration is available at /workplaces/ with audited
revisions and employee read-only access. Clock-in/out is available at /attendance/ for controlled testing;
see ../ATTENDANCE_IMPLEMENTATION.md for device/privacy/policy acceptance limits before real attendance use.

Production WSGI/ASGI/Celery entry points require explicit validated production
configuration. Local manage.py development commands retain their existing settings.
See ../PRODUCTION_CONFIGURATION_GUIDE.md before attempting deployment.

Custom screens include an Appearance control for System/Light/Dark mode. The
preference stays in the browser and preserves manufacturer branding. See
../APPEARANCE_GUIDE.md for usage and verification scope.

This is the first implementation increment, not a complete or production-ready ERP.
Unused legacy ERP apps, templates, assets and route inventory are archived under
backups/source_cleanup_20261026_115444; enabled application code remains in
backend/frontend/templates/static. The original ERP directory is untouched.
No original database, secrets, virtual environment or Git history was copied.

## Local setup

Use only `.env` for local configuration, `.venv` for Python and `requirements.txt`
for dependencies. `.env` contains the existing local runtime and maintenance
database settings. Web/worker settings exclude maintenance credentials from the
loaded process environment; explicit maintenance commands load them when needed.
Do not commit or share `.env` or its private backup copies. Production services
still require separately provisioned credentials and access controls as described
in deploy/ubuntu/README.md.

The verified Windows testing environment uses standalone Python 3.13.17 and
Django 5.2.18 in `.venv`. This is the only supported project environment.
Obsolete environments and dependency lists are archived under backups/environment_cleanup_20261026_113756.
Existing accounts and database are
preserved; do not reseed manufacturers or recreate accounts to switch runtimes.

From the platform directory, stop your own previous development server and run:

```powershell
deactivate  # If the old (venv) environment is currently active
.\.venv\Scripts\Activate.ps1
python --version
python -m django --version
python manage.py check
python manage.py runserver
```

Expected versions in the supplied environment are Python 3.13.17 and Django
5.2.18. Django 4.2.7 in the archived `venv` cannot load current models that use
`CheckConstraint(condition=...)`. Switch to `.venv`; do not rewrite constraints
or regenerate migrations to accommodate the old environment. To check for model
changes without writing migration files, use:

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

Alternatively, activation is unnecessary when running
`.\.venv\Scripts\python.exe manage.py runserver` directly. The standalone base
interpreter is at `runtimes/Python313/python.exe`; keep it while using `.venv`.
For a fresh machine, install a maintained compatible Python, create a new virtual
environment and run `python -m pip install -r requirements.txt`.
requirements.txt is the single dependency file and includes the verified Windows
dependency versions; Ubuntu installation remains unverified. See
../DEPENDENCY_UPGRADE_VALIDATION.md for upgrade evidence and limitations.

Visit http://127.0.0.1:8000/. Sign in with your existing account through the custom AJAX login page.
The local runserver command enables debug/static serving by default. WSGI/ASGI
keep debug disabled; an explicit DJANGO_DEBUG environment value overrides this.
The platform superuser manages manufacturers in the custom workspace. Use Add
manufacturer to create a workspace with its administrator, or use Accounts on an
existing manufacturer row to create an administrator for Barge Cranes or Aircare.
Manufacturer admins create employee accounts in People & access. No default
passwords or user accounts are seeded. Django admin remains a maintenance tool.

Custom pages are plain HTML in templates/Authentication/platform_login.html and
templates/Dashboard/platform_workspace.html with CSS and JavaScript in static/platform/.
They are served without Django template interpolation and load data through JSON APIs.
All custom data tables (manufacturers, accounts, workflows and orders) have server-side
pagination, search, counts and 10/25/50 row sizes. Every custom select uses locally
bundled Select2 4.0.13 with jQuery 3.7.1. Remote manufacturer/workflow dropdowns also
paginate search results. See https://select2.org/getting-started/installation/.

    python manage.py test core Commercial ManufacturingMasters ManufacturingEngineering ManufacturingSupply --settings=manufacturer_erp.maintenance_settings
    python manage.py check

APIs use JWT authentication (backend/core/jwt.py). The browser receives an HttpOnly
JWT cookie and sends CSRF tokens on writes. Bearer Authorization headers are also
accepted. Login replaces the user's previous active token; tokens expire after one
hour and logout revokes them. Django admin keeps its separate maintenance session.
Sign in again after this upgrade; the former application sessions no longer grant API access.

Routes:
POST /api/User/login; POST /api/User/logout;
GET /api/manufacturers/; GET/POST /api/<tenant>/orders/;
POST /api/<tenant>/orders/<id>/advance/ with the current integer revision.
Creating an order requires reference, customer, product and a tenant-owned workflow ID.
The manufacturer dashboard includes route viewing and tracking with AJAX forms.
Legacy/manual tracker records support stage progression with history and revision checks.
Confirmed commercial orders use controlled document handoffs: engineering begins
design and released BOMs advance the tracker only after all order lines are covered.
No stock movements are posted by clicking a tracker stage.

## Next implementation work

Enquiry, quotation and sales-order/confirmation screens are now available under
Enquiries & sales (/commercial/). See ../COMMERCIAL_WORKFLOW_GUIDE.md for steps,
validation, role access and current boundaries. Item/customer/vendor masters are
available under /masters/; engineering drawings, standard/order BOMs and approval/
release are available under /engineering/. See ../MASTER_RECORDS_GUIDE.md and
../ENGINEERING_WORKFLOW_GUIDE.md. Purchasing, inspected receipts/returns and the
stock quantity ledger are available under /supply/; see ../PURCHASING_INVENTORY_GUIDE.md.
Production, material issue, quality, finished output, packing and delivery are
also available; see the current workflow testing section below.
The full application is not production-ready; see
../MORNING_HANDOVER.md for the verified/pending checklist and testing steps.

1. Confirm exact Aircare route and complete four-module requirements; retain Barge's supplied 12 stages.
2. Validate real SMTP and Redis worker/beat behavior; local identity, subscription enforcement and request notifications already exist.
3. Rehearse any remaining legacy business-data import with tenant ownership; retain forced PostgreSQL RLS on enabled modules.
4. Complete agreed accounting/valuation/RMA and attendance/payroll requirements without inventing manufacturer policies.
5. Complete fresh-host deployment, off-host recovery and manufacturer pilot acceptance.

The working copy now uses PostgreSQL manufacturer_erp1. All three local accounts
and manufacturer configurations were imported and verified on 23 October 2026.
Existing ERP test data is preserved. PostgreSQL RLS now protects the enabled
order/event tables; the web server uses a restricted runtime role. Production
hardening and legacy business-module tenancy refactoring remain pending.
See ../TENANT_ISOLATION_COMPLETED.md. Schema migrations now require
--settings=manufacturer_erp.maintenance_settings; never use that setting for runserver.

## Structure and database

Manufacturer branding is configured under Company profile, including validated
logo upload and live preview. Employees inherit their company's branding.
Dedicated company login URLs: /m/barge-cranes/login/ and /m/aircare/login/.
See ../MANUFACTURER_BRANDING_COMPLETED.md for configuration and upload limits.

See ARCHITECTURE.md for the frontend/backend separation, URL includes, JWT
middleware, response format and current database tables. Platform users now live
in manufacturer_erp1/auth_user. The pre-cutover development.sqlite3 is archived
under backups/source_cleanup_20261026_115444. See ../POSTGRESQL_MIGRATION_COMPLETED.md
for backup and verification details.

## Current manufacturing workflow testing

Production and quality are available at /production/; packing plans and approved stock holds are available at /fulfilment/. Use the manufacturer workspace links after signing in. See ../PRODUCTION_WORKFLOW_GUIDE.md, ../PACKING_WORKFLOW_GUIDE.md and ../MORNING_HANDOVER.md. The complete application is still under development.

Verified full suite: 290 PostgreSQL tests, including a JWT/restricted-role enquiry-to-delivery API lineage, four backup-command checks five production-configuration checks, runtime database gates, GPS validation and workplace configuration. The original order tracker reaches Delivery. See ../MANUFACTURING_CHAIN_ACCEPTANCE.md and ../PRODUCTION_CONFIGURATION_GUIDE.md. Report desktop browser checks and local matched restore rehearsal also passed. Run:

```powershell
python manage.py test --settings=manufacturer_erp.maintenance_settings --noinput
```

Use ordinary settings for runserver. Maintenance settings are for migrations and tests only.

Shipments and delivery are available at /shipments/ after preparing packed packages. See ../SHIPPING_WORKFLOW_GUIDE.md. Controlled dispatch posts stock movements; full/partial receipts require evidence, and refused/damaged goods require physical return inspection. The broader application remains incomplete.

Subscription administration is available at /access/. Existing manufacturers remain development-only local pilots; configure actual periods before production. New manufacturers are blocked pending access setup. See ../SUBSCRIPTION_ACCESS_GUIDE.md.

Email-code sign-in and Forgot password are on the existing branded login page; security history is at /security/. Local development mail is written to the temporary outbox, with no external delivery. See ../EMAIL_IDENTITY_GUIDE.md for testing and production SMTP prerequisites.


Employees and reporting are available at /people/, and employee requests at /requests/. Manufacturer Admins configure actual request types and reporting managers. Any one captured manager who remains assigned can decide; draft privacy, revisions, reasons and histories are retained. See ../PEOPLE_WORKFLOW_GUIDE.md and ../EMPLOYEE_REQUESTS_GUIDE.md. Actual attendance/payroll effects and remaining accounting/background/reporting/deployment work are not delivered by request approval.


Notifications is available at /notifications/: private request updates, optional recipient-controlled email and Manufacturer Admin delivery monitoring. A durable PostgreSQL outbox feeds configured Celery/Redis workers. Real email defaults disabled; no Redis service is installed in this local Windows environment. See ../NOTIFICATION_WORKFLOW_GUIDE.md for local file-only testing, worker setup, evidence and remaining limits.


Manufacturing reports are implemented at /reports/: stock reconciliation, posted ledger, current material WIP and dispatch/delivery reconciliation. Admin CSV exports record immutable audit/checksums. Backend, restricted-role and desktop browser checks passed. See ../MANUFACTURING_REPORTS_GUIDE.md.


A local code/database/media restore rehearsal passed against a uniquely named scratch database: 110 tables, 793 rows, 70 forced-RLS tables, 79 active sequences, 786 source files and both uploaded files. The recovered application passed restricted-role API/frontend/static/logo probes; its test writes rolled back and its scratch database was removed. See ../RESTORE_REHEARSAL_GUIDE.md. Fresh Ubuntu/server recovery and whole-application production acceptance remain pending.

Commercial customer/item master copying: see ../COMMERCIAL_MASTER_COPY_GUIDE.md.

Default test discovery and empty-suite release protection: see ../TESTING_GUIDE.md.

Financial reports are available at /financial-ledger/: retained entries/reversal
links, exact account opening/movement/running/closing balances, and trial balance.
Reports are read-only, paginated, manufacturer-branded and use local Select2.
Empty real ledgers do not imply supplied opening balances or posting readiness.
See ../FINANCIAL_LEDGER_REPORTS_GUIDE.md for scope and verification limits.


Roles & permissions is available at /permissions/ for Zentro and manufacturer
administrators. Zentro chooses the manufacturer and saves Company entitlement. The Manufacturer
Admin creates company roles within that grant, then uses Assign employee roles to
select an employee and assigned role. Built-in role tabs and retained revision
histories remain available. Reducing a Zentro grant immediately limits every role.
Custom Manage covers supported manufacturing operations; company administration
and financial mutations retain their separate authority. See ARCHITECTURE.md for
exact scope and grouped-menu limits.


Employee joining and manual-attestation payroll are available at `/workforce/` under the People menu. See `../EMPLOYEE_ONBOARDING_PAYROLL_GUIDE.md` for admin/employee privacy, assigned-manager corrections, policy setup, independent review and remaining automatic/statutory payroll scope. No real policies/salaries were seeded. Quotation outbox setup and local/live delivery semantics are in `../QUOTATION_EMAIL_GUIDE.md`; live sending remains disabled until explicitly configured. Calendar and authenticated file-preview controls are locally hosted.
