# Notifications and background delivery

## What is available

Sign in with an assigned manufacturer account and open Notifications from the workspace, Employees & reporting or Requests & approvals. Each manufacturer keeps its own name, logo and color.

Submitting a request creates private in-app updates for captured reporting managers. Approval, rejection and withdrawal update the requester and other captured managers, excluding the actor. Draft edits do not notify managers. Notifications are stored in the same database transaction as the source event, with one notice per event/recipient. Rolling back the request also rolls back its notifications; broker availability does not determine whether a business transaction can commit.

## Recipient testing

1. Open My notifications. Use search, unread filtering, row count and Previous/Next. Marking read is idempotent and affects only your own inbox.
2. Open request marks the notice read and filters the accessible request register by its reference. The backend still checks current access. A notice does not grant permission to a request.
3. Email preferences are disabled by default. Opt in using your assigned email and a change reason. Preference changes are versioned and retain a paginated history. Other administrators cannot opt you in through these endpoints.
4. Opting in affects future events; old in-app notices are not resent. Opting out suppresses pending messages when the worker checks them. In-app updates are retained.

## Manufacturer Admin delivery monitor

Email delivery monitor shows this manufacturer's queued jobs, status, attempt counts, safe result codes and paginated immutable history. It does not expose raw addresses, passwords, leases or private request details. Local saved means test storage, Sent means SMTP server acceptance, and neither proves that a human read the message.

The worker checks active membership/account, subscription access, opt-in, unchanged assigned email and current source visibility before sending. Resolved review requests, superseded revisions and removed review managers are suppressed. Email includes only a generic request reference/update, manufacturer branding and an instruction to sign in. Private justification/reasons are not emailed.

Failed/skipped jobs can be explicitly retried with a reason. An uncertain outcome additionally requires acknowledging duplicate risk. A lost worker/expired lease or interrupted transport can have sent already; such jobs are never silently retried. Retry keeps total attempts and history, resets the current retry cycle, and rechecks recipient eligibility. A skipped opted-out message will remain suppressed until the cause is resolved.

## Local development

External notification email defaults disabled through NOTIFICATION_EMAIL_ENABLED=0. The real database currently has no notification fixtures or opted-in users. In-app notices work without a broker or email server.

For one local file-only delivery batch in PowerShell, from platform with its venv activated:

```powershell
$env:DJANGO_DEBUG = '1'
python manage.py process_notifications --local-test --limit 50
```

This command forces Django's file backend for that invocation and saves under the existing temporary mail outbox outside the project. It never sends external email. Local test mode is rejected unless DEBUG is enabled. Without --local-test, the command respects the configured transport and disabled-by-default email flag. It prints counts/mode only. Do not use DEBUG as a production delivery workaround.

## Celery and Redis setup

Celery 5.6.3 with Redis transport is installed and pinned. manufacturer_erp.celery loads namespaced settings and discovers Notifications.tasks.drain_outbox. Beat schedules a bounded outbox scan every 30 seconds; the task carries no recipients/content in Redis. JSON serialization, a dedicated manufacturer_notifications queue, late acknowledgement, prefetch 1, a task limit and Redis visibility timeout are configured. Jobs remain in PostgreSQL if publishing or worker execution is unavailable; another periodic scan can find them. The integration follows [Celery's Django setup](https://docs.celeryq.dev/en/stable/django/first-steps-with-django.html) and [Redis transport documentation](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html).

Ubuntu deployment must provide a private Redis service, the application's ordinary restricted PostgreSQL settings and separate worker/beat processes. Example commands after activating the deployment venv:

Production worker/beat now default to manufacturer_erp.production_settings and require complete private production configuration. For intentional local testing only, explicitly set DJANGO_SETTINGS_MODULE=manufacturer_erp.settings first. Never use maintenance settings or credentials in a worker. See PRODUCTION_CONFIGURATION_GUIDE.md.

```text
celery -A manufacturer_erp worker -Q manufacturer_notifications --concurrency=2 --loglevel=WARNING
celery -A manufacturer_erp beat --loglevel=WARNING
```

Run only one beat scheduler and place its writable schedule file in an approved deployment runtime directory. SMTP requires the actual EMAIL_BACKEND/HOST/sender/TLS or SSL configuration and explicit NOTIFICATION_EMAIL_ENABLED=1. Do not enable both TLS and SSL. Identity OTP retains its separate explicit SMTP enable flag. Credentials are external configuration, not committed examples.

No Redis executable, Docker or installed WSL environment was found here. Actual Redis-backed Ubuntu worker/beat, broker outage/restart and real SMTP acceptance/delivery remain unverified. A real Celery worker was tested over a local memory transport; that is not claimed as a Redis integration test. No system feature, public service, paid subscription or external account was installed or enrolled.

## Verified evidence

- Combined PostgreSQL suite passed 240 tests in 79.123 seconds. After the final bounded-worker and database recipient/audit guards, all 16 focused notification tests passed in 8.899 seconds. These include transactional rollback/idempotency, opt-out/email changes/deactivation, resolved/removed-manager suppression, uncertain outcomes, lease expiry, safe nonacceptance backoff, RLS, forged audit/address rejection and an actual Celery worker via local transport.
- Actual restricted-role smoke passed opt-in, atomic request-event integration, private inbox, local-only email saving and stale-source suppression. Repeated after Notifications 0003. Every fixture rolled back; existing user hashes compared equal.
- Backup before Notifications 0001/0002: before_notifications_20261025_011619/database.dump, 813348 bytes; before final 0003: before_notifications_20261025_012714/database.dump, 861400 bytes. Archive listings verified. EmployeeRequests 0004 and Notifications 0001–0003 applied. Five notification tables force RLS with tenant composite references; no runtime DELETE privileges, notice update limited to read_at. Preference actor and actual opted-in recipient/address are checked in PostgreSQL.
- Final real database: users/memberships/profiles 3/1/1; notices/deliveries/preferences/preference-history/attempts 0/0/0/0/0; requests/events 0/0; notification email mode disabled. Existing authentication rate/audit records were retained, not deleted. No pending model/migration changes; pip check passed. requirements.lock.txt records installed runtime versions without credential-bearing index URLs; Ubuntu install verification remains pending.
- Isolated browser used 12 synthetic SQLite requests, separate cookies/media and in-memory email. Passed inbox pagination/read counts, source navigation, Select2 preferences and audit history, delivery filters, explicit uncertain retry and subsequent opt-out suppression/history. Screenshots notification-inbox-preview.png, notification-preferences-preview.png, notification-delivery-monitor-preview.png, notification-retry-history-preview.png. Preview failure on the synthetic testserver host was corrected only in the temporary preview configuration.

This milestone covers request notifications. Manufacturing/procurement/subscription notification integrations, timed reminders, operational worker monitoring, real Redis/SMTP, desktop/mobile/accessibility/pilot acceptance and deployment/restore rehearsal remain pending. Accounting/valuation/RMA, attendance/payroll policies, reports and missing discovery requirements are still incomplete. The entire application is not certified production-ready.
