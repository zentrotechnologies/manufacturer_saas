# Local matched restore rehearsal

## Verified result — 25 October 2026

A fresh backup was restored to a uniquely named local scratch database and separate application/media directories. The working manufacturer_erp1 database was not overwritten, dropped or repaired. Only scratch databases created by the verifier were removed. An independent catalog check found zero remaining rehearsal databases, and working user/membership/report-audit/stock-movement counts remained 3/1/0/0.

Final evidence is platform/backups/restore_rehearsal_20261025_100537/verification.json. The matching artifacts in that folder are database.dump, application.zip, media.zip, application_restored/ and media_restored/.

| Check | Result |
|---|---|
| Database tables | 110 tables, 793 rows; exact per-table row digests matched |
| Schema | Columns, constraints, indexes, triggers, functions and RLS policy definitions matched |
| Privileges | Runtime table, column and function privileges and function security ownership/configuration matched |
| Forced RLS | All 70 protected tables returned zero rows without authenticated tenant context under the non-superuser, non-bypass runtime role |
| Positive tenant check | An assigned administrator could read the expected tenant work profile under normal local-pilot access semantics |
| Active ID sequences | 79 checked against restored maximum IDs, actual increments, ranges and non-cycling requirements |
| Uploaded files | Both media files and both active installed-model file references recovered; SHA256 hashes matched |
| Application source | 786 files, 7,732,281-byte code archive; restored file hashes matched |
| Database archive | 870,198 bytes; archive listing and actual restore passed |
| Recovered application | System checks, JWT/context, all four report APIs, CSV export, frontend/static lookup and configured manufacturer logo retrieval passed from the restored source directory |
| Probe mutations | Recovered-application test writes were rolled back; all restored table digests matched again afterward |
| Cleanup | Scratch database removed; independent catalog inspection confirmed none remain |

The database row count includes retained legacy tables and Django metadata. It is not a claim that the live pilot already contains posted manufacturing transactions.

## How the verifier protects the working copy

platform/backups/verify_restore.py only accepts the configured loopback PostgreSQL instance. It captures a read-only repeatable-read snapshot and gives that same snapshot to pg_dump, so comparison and archive describe the same database state. It creates a new database from template0 with the source encoding/collation, then restores directly into the new name. It deliberately does not pass --create or --clean to pg_restore. PostgreSQL documents that --create changes which database name receives the restore; the new-name approach follows the [official restore example](https://www.postgresql.org/docs/16/app-pgrestore.html#APP-PGRESTORE-EXAMPLES). Snapshot sharing follows [pg_dump's snapshot option](https://www.postgresql.org/docs/16/app-pgdump.html).

The scratch name must match a fixed random-prefix pattern, differ from the working name, and have been absent before creation. The verifier remembers its OID and checks that identity again before cleanup. It never uses DROP ... FORCE or terminates other sessions. Public connection access is revoked on the scratch database; owner access is used for recovery and SET ROLE for runtime validation. A cleanup failure is recorded rather than forcing deletion.

Code and media archive extraction validates that every resolved target remains inside its designated restored directory. Source inventories are rechecked for changes. Virtual environments, backups, media, compiled caches, database files, environment files and common private-key files are excluded from the code archive. Dependencies and private deployment settings must be provisioned separately; existing legacy source may still contain historical configuration, so these artifacts remain private project backups.

The recovered application runs in a separate process whose working directory and module paths are asserted to belong to application_restored/. Its database name is asserted to be the scratch name before issuing a token or making test writes. Database, signing and host configuration is passed privately through the child environment. Email is forced to in-memory storage with notification delivery disabled. The configured logo is read from media_restored/ and compared to the served bytes. No server listener, public deployment, real email, purchase or enrolment is involved.

## Schema comparison detail

Initial rehearsal comparisons flagged PostgreSQL's reparse of literal varchar arrays cast to text arrays into equivalent per-element casts. Table row digests already matched. The verifier now normalizes only that exact literal-only notation in constraint/policy comparisons; it does not remove arbitrary casts or ignore other SQL differences. The subsequent full schema, privilege and row comparison passed. Failed trial scratch databases were also removed.

A recovered-application probe initially closed a streaming FileResponse directly inside its rollback transaction, causing Django's request-finished connection cleanup to close that connection. The probe was corrected to consume Django test-client streaming iterators; the application itself did not need a change. The final recovered-source probe passed and left restored rows unchanged.

## Repeat the local rehearsal

From platform with the project venv and private maintenance configuration available:

```powershell
python backups/verify_restore.py
```

This creates another private backup set, a new scratch database and recovered directories. It prints only result/count/path summaries; detailed diagnostics stay in the backup directory. Do not manually point restore commands at the working database or turn a failed verification into a claimed success.

## Limits before production acceptance

This was a local same-cluster PostgreSQL 16 recovery with existing roles and installed dependencies. It does not prove fresh Ubuntu installation, role/secret recreation on a new server, Redis worker/beat restart, real SMTP, Nginx/Gunicorn/TLS, off-host encrypted retention, scheduled backups, agreed recovery time/data-loss objectives or an operational failover. Those gates remain pending.

The filesystem inventories were observed stable around the database snapshot; this is not a replacement for a production write-quiescence or coordinated storage-snapshot procedure. Current platform media and active installed-model file references were verified. Legacy media outside the platform media root and historical SQLite sources were not migrated or validated by this rehearsal; the original ERP source remains retained.

The entire Manufacturing SaaS remains incomplete: accounting/valuation/RMA, attendance/payroll and missing discovery/module definitions still require development/validation. Dependency security and supported-runtime review is the next production-readiness task, followed by those outstanding business modules.

## Journal recovery verification — 25 October 2026

Final matched recovery: backups/restore_rehearsal_20261025_130942/verification.json verified 120 tables/851 rows/80 forced-RLS/two media files. Recovered-source JWT/restricted-role journal setup/create/exact-retry/edit/original-history/frontend/static checks passed, with all fixture writes rolled back; scratch database removed. All seven working accounting tables remain empty. Previous backups retained. This is the local Windows PostgreSQL cluster, not a fresh Ubuntu/disaster-host proof.

## Evidence recovery verification —25 October2026

Final matched backup/recovery at backups/restore_rehearsal_20261025_172336/verification.json verified122 tables/863 rows/82 forced-RLS/two media files/two active file references, with no pending source migrations. Recovered-source JWT/restricted-role journal and protected-evidence lifecycles passed (upload/exact retry/checksummed downloads/withdrawal/retained original). Probe rows rolled back; only its generated scratch file removed; original restored-media hashes preserved; scratch DB removed. Both working evidence tables have zero rows. Prior backups retained. Local Windows/PostgreSQL recovery does not prove a fresh Ubuntu deployment.

## Saved-revision recovery and cleanup —25 October2026

Final matched recovery at backups/restore_rehearsal_20261025_180430/verification.json verified122 tables/863 rows/82 forced-RLS/two original media files, no pending source migrations. Restored-source saved R0 print data, no-store header, paired frontend and asset path passed, alongside journal/evidence lifecycles. Scratch recovery DB removed. Separate PostgreSQL browser preview DB was removed after exact recorded name/OID and no-active-connection checks; no forced disconnection or working DB change.
