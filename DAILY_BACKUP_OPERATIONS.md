# Unattended backup and verification

From platform, run:

```powershell
.\.venv\Scripts\python.exe manage.py backup_platform --settings=manufacturer_erp.maintenance_settings
```

This command creates a matched PostgreSQL/source/uploaded-file backup and performs the existing guarded scratch-database recovery checks. It preserves every previous backup and the working database. It exits nonzero on failure. The status is written atomically to backups/scheduled-backup-status.json with UTC start/finish timestamps. Diagnostics remain in the private backups directory and must never be served publicly or pasted without review.

Fresh recovered source archives deliberately exclude prior backups. The command and direct recovery helper now create a missing project-local backups directory before starting, with0700 creation permissions on platforms that implement POSIX modes. They refuse a file, symbolic link or redirected junction at that location rather than overwriting or following it. Existing directory permissions/Windows ACLs are not silently changed; verify deployment access controls separately.

Only maintenance settings are accepted. Do not give these database credentials to the application server, Celery workers or tenant users. Recovery tooling is maintained at helpers/verify_restore.py so it is included in source archives; backups/verify_restore.py remains a compatibility entry point. The local-only database-host restriction and scratch name/OID cleanup guards remain in force.

An exclusive .scheduled-backup-lock prevents overlapping command invocations. After a crash, inspect actual processes and any scratch database before manually removing the lock. The command never steals a lock or deletes old archives. A scheduler should wait for completion rather than forcibly killing recovery on a short timeout. Monitor terminal success/failure and age of the last verified timestamp; the mere existence of a status file is not proof of a current successful run.

## Verified locally — 25 October 2026

- Fresh-directory bootstrap fix: seven focused backup tests passed0.130s, covering missing folder, preserved file conflict, redirected-path refusal, settings/overlap guards and terminal status/failure behavior. Fresh-folder test uses a stubbed subprocess; it does not prove a fresh Ubuntu installation.
- Actual matched backup/recovery after the fix passed: restore_rehearsal_20261025_121646/verification.json verified, scratch removed,113tables/812rows/73forced-RLS/two media files and recovered-source application probe passed. Session56900 terminal0. No previous backup/data replacement. Existing290-test domain-suite evidence remains separate; no293 combined run claimed.

- Actual command completed successfully twice, including after moving the maintained helper into archived source. Final proof: backups/restore_rehearsal_20261025_110922/verification.json; scheduled-backup-status.json verified/exit0 and finished timestamp recorded.
- Normal runtime settings were rejected before backup work began.
- Four focused tests passed: runtime-settings denial, existing-lock refusal, failed-child status/own-lock cleanup, successful terminal status. Initial sandbox temp-directory failure was resolved by selecting a writable workspace temp directory; the test assertions were not weakened.
- Existing249 application PostgreSQL tests remain the prior domain regression evidence. These four operational tests are additional focused checks, not a claimed combined253-test run.

## Still required for daily production backups

No daily OS schedule has been installed in this milestone. Configure the agreed Ubuntu host's scheduler after provisioning and verify an actual scheduled run, missed-run detection and operator failure monitoring. Windows local verification does not prove Ubuntu scheduling or restore behavior. Confirm backup frequency/time, storage capacity, retention policy, encryption, off-host destination and recovery objectives before production; none are silently invented here. Backups currently share the local machine and therefore do not protect against its loss. Secrets and OS roles must be provisioned separately, as documented in RESTORE_REHEARSAL_GUIDE.md.

## Evidence recovery verification —25 October2026

Final matched backup/recovery at backups/restore_rehearsal_20261025_172336/verification.json verified122 tables/863 rows/82 forced-RLS/two media files/two active file references, with no pending source migrations. Recovered-source JWT/restricted-role journal and protected-evidence lifecycles passed (upload/exact retry/checksummed downloads/withdrawal/retained original). Probe rows rolled back; only its generated scratch file removed; original restored-media hashes preserved; scratch DB removed. Both working evidence tables have zero rows. Prior backups retained. Local Windows/PostgreSQL recovery does not prove a fresh Ubuntu deployment.


## PostgreSQL client discovery on Windows and Ubuntu

The helper no longer hard-codes Windows executable paths. Set PG_BIN_DIR to an absolute matching PostgreSQL client directory in the backup/maintenance environment when needed. For Ubuntu/PostgreSQL16, a typical package directory is /usr/lib/postgresql/16/bin; verify the installed path rather than assuming it. Otherwise both pg_dump and pg_restore must be discoverable on PATH. When neither is present on Windows, the standard ProgramFiles/PostgreSQL/<server-major>/bin folder is checked. A partially available PATH pair or invalid explicit directory fails rather than silently mixing installations.

Both clients must report the same major version as the connected server before a dump starts. This is a conservative gate for restoring into the same local server: newer dump output is not guaranteed to load into an older-major target, even if sourced there. See [official PostgreSQL16 pg_dump documentation](https://www.postgresql.org/docs/16/app-pgdump.html). No shell command text is built, and no credentials are added to tool arguments. Ubuntu wrapper symlink basenames are preserved so pg_wrapper can select the requested operation.

Client discovery unit tests exercise POSIX and Windows branches; actual fresh Ubuntu client execution, permissions, locales, system scheduling and monitoring remain unverified. This portability change does not install a daily schedule or create off-host backups.

Local evidence after portability change: full371 PostgreSQL tests passed108.361s; actual dump/list/restore/source/media/runtime probes passed at platform/backups/restore_rehearsal_20261025_190238/verification.json,122 tables/864 rows/82 forced-RLS/two media, client major16, no pending migrations, scratch removed. All prior backups retained. This is Windows execution and simulated POSIX path coverage, not fresh Ubuntu acceptance.
