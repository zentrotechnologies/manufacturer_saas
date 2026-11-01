# PostgreSQL migration completed — 23 October 2026

The working copy now uses **manufacturer_erp1** through its private, Git-ignored
platform/.env. The original source directory on D: is untouched.

## Verification

- Backed up PostgreSQL and restored it into a separate rehearsal database.
- Verified row counts and data fingerprints across all 36 restored tables.
- Rehearsed the core migrations and account/configuration import.
- All 24 automated tests passed against PostgreSQL.
- Took fresh PostgreSQL and SQLite backups before final cutover.
- Applied core.0001_initial and core.0002_accountsession to manufacturer_erp1.
- Imported and verified 3 users, 2 manufacturers, 1 existing membership and 2 workflows.
- Preserved user IDs, password hashes and configured memberships. Permission
  mappings use natural keys rather than copying permission IDs between databases.
- Compared every imported field with both the source snapshot and current SQLite source.
- Confirmed all 26 legacy ERP test tables are unchanged.
- No JWTs or sessions were imported. Sign in again after restarting the server.
- A fresh private local JWT signing key was configured.
- Confirmed the saved configuration selects PostgreSQL and no migrations are pending.

## Tables to inspect

| PostgreSQL table | Purpose |
|---|---|
| auth_user | The three platform accounts, with hashed passwords |
| core_manufacturer | Barge Cranes and Aircare |
| core_membership | Manufacturer assignments and roles |
| core_workflow | The two configured routes |
| core_accountsession | New login token identifiers/revocation |
| User_user | Separate, unchanged legacy test account |

Memberships were retained exactly as configured; names in usernames do not
automatically establish manufacturer access. Legacy ERP test records remain
unassigned and their unsafe business routes remain disabled.

## Backups

- Rehearsal: platform/backups/postgres_20261023_031752/.
- Final pre-cutover backup, SQLite snapshot and verification manifest:
  platform/backups/cutover_20261023_031951/.
- Rehearsal database retained: manufacturer_erp1_rehearsal_20261023_031752.

Backups contain private data, are Git-ignored and were not uploaded. The original
development.sqlite3 is preserved but is no longer the active database.
Before any rollback, preserve PostgreSQL writes made after cutover. Do not
silently switch back to stale SQLite data.

## Next actions

Restart python manage.py runserver, sign in with existing credentials, and refresh
the public schema in your PostgreSQL database browser. No password reset is
required for the three imported platform accounts.

Next development: PostgreSQL RLS and a restricted runtime database role, followed
by the enquiry/quotation/sales-order flow. Email OTP/recovery, subscriptions and
the remaining ERP modules are still pending. Discovery Rounds 1–5 remain needed
to finalize the other business modules.
