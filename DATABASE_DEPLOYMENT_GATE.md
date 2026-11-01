# Runtime database deployment gate

Run this with the private production environment and restricted runtime credentials:

```text
python manage.py check --deploy --database default --settings=manufacturer_erp.production_settings
```

This read-only check rejects non-PostgreSQL databases; superuser, BYPASSRLS, CREATEROLE or CREATEDB flags; membership in elevated roles; ownership or membership in a protected-table owner's role; and CREATE privilege on the public schema. It also requires all88 recorded tenant tables to exist with RLS, FORCE RLS and at least one policy. The required table names are versioned at platform/backend/core/rls_required_tables.json. Review/update this baseline alongside new tenant-schema migrations; the check does not automatically certify future tables.

Without --database, deployment checks emit core.W001 rather than pretending database security was inspected. Query/connection failures emit a generic core.E006 without including DSNs, passwords or raw exception details. Checks never grant, revoke, alter policies or change business records.

## Verified — 25 October 2026

Actual local runtime connection passed the final check, including owner-role/elevated-role membership checks and the73-table baseline. Five new focused tests cover restricted success, unsafe privileges/ownership/schema creation/membership, disabled RLS, missing database selection and sanitized connection failure. Combined with the existing five production-configuration tests,10 focused tests passed in4.675s. The prior259-test PostgreSQL suite remains separate evidence; no264-test combined run is claimed.

The check validates presence/enablement and runtime privileges. It does not prove that every policy expression is correct or complete, nor does it replace tenant-boundary/API tests, live host network controls, fresh-host role provisioning or a manufacturer pilot. Earlier restricted-role end-to-end workflow and isolation tests remain the stronger behavioral evidence. Current local success does not certify an unprovisioned Ubuntu deployment.


Accounting update — 25 October 2026: the applied-schema baseline now includes four accounting configuration tables (77 total), each with forced RLS. The actual restricted runtime gate passed after migration. The historical 73-table result above predates this change.

Journal-draft update — 25 October 2026: the baseline now includes three additional journal tables (80 total) with forced RLS. See ACCOUNTING_JOURNAL_GUIDE.md for behavioral checks; earlier 73/77-table results are historical.

Evidence update —25 October2026: two additional forced-RLS evidence tables bring the applied baseline to82. Actual runtime gate passed; source/behavioral checks are detailed in ACCOUNTING_EVIDENCE_GUIDE.md. Earlier table counts are historical.


Journal-review update —26 October2026: four additive review tables bring the manifest to86 forced-RLS tables. Applied-schema JWT/restricted-role lifecycle and isolation passed; restored-schema review probe and exact schema/grant/security comparison passed at backups/restore_rehearsal_20261026_022208/verification.json. The complete production-profile command was attempted without a prepared production environment and correctly refused missing explicit DJANGO_DEBUG=0 before connecting; no new complete production-profile pass is claimed. Real host/domain/TLS/Redis/SMTP acceptance remains pending.


Ledger storage update —26 October2026: two immutable ledger tables bring the required baseline to88. Actual runtime_database_security check passed under zentro_manufacturer_app with all88 tables present and no elevated privileges. Runtime ledger INSERT remains denied; source/reversal/isolation acceptance ran in a fully rolled-back maintenance fixture. Final matched recovery is backups/restore_rehearsal_20261026_023354/verification.json. This focused database gate is not a complete production-profile/Ubuntu deployment pass.
