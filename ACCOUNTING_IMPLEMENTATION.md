# Accounting implementation — setup and journal drafts delivered, ledger pending

## Confirmed manufacturer requirements

Both Barge Cranes and Aircare use INR (Indian rupees) as their base currency and a financial year from 1 April through 31 March of the following year, as explicitly confirmed by the user on 25 October 2026. Foreign-currency transactions are a separate unconfirmed policy; existing commercial currency choices are unchanged.

Stock valuation, tax/invoice treatment, actual account mappings, opening balances and accounting maker/approver roles remain pending. No automatic purchase/sales/inventory/payroll financial posting is enabled. Existing commercial totals and stock quantities are not a general ledger or stock valuation system.

## Available for controlled testing

Manufacturer administrators can open **Accounting setup** from their workspace or `/accounting/?manufacturer=<slug>`.

1. Start in **Books**. Add the actual book code, name, optional description and reason. INR is the confirmed currency. Do not enter demonstration accounts or balances into a real manufacturer unless intentionally testing them.
2. Choose **Financial years**. Select an active book with the searchable dropdown and enter 1 April; the form suggests the following 31 March. The server and PostgreSQL independently reject other annual calendars. Set open/closed and active/inactive explicitly. Closing currently records configuration; future journal posting must enforce this state.
3. Choose **Chart of accounts**. Select an active book, enter an accountant-approved code/name, choose asset/liability/equity/income/expense and select posting or grouping account. No sample chart is created automatically. Grouping is currently an eligibility flag; parent/child chart hierarchy is not implemented.
4. Open a record to edit its name, description or applicable status and provide a reason. Codes, book assignments, account types, currency and annual dates are permanent; deactivate and create a corrected identity when necessary. Reactivate an inactive book before editing its children.
5. Review the saved details and retained change history. Registers and history are paginated; register page sizes are 10/25/50. Search, active filters and remote searchable book selection are provided. All select controls use local Select2. Manufacturer logo/colour, appearance and responsive navigation are shared with the existing workspace.

Both API and database access are currently manufacturer-admin only. Employee accounting roles await confirmation. Platform superusers have no business-data bypass. No real book, year, account or accounting event was seeded in the working database; verification fixtures were rolled back or confined to isolated SQLite/media.

## Structure and API

- Backend: `platform/backend/Accounting/` — models, strict serializers, transactional configuration service, API views, routing, migrations and tests.
- Frontend: `platform/frontend/Frontend_Accounting/`, `platform/templates/Accounting/configuration.html`, `platform/static/platform/accounting.js` — plain HTML/CSS/JavaScript/AJAX; no Django admin business forms.
- `/api/Accounting/<tenant>/books/`, `/years/`, `/accounts/`: paginated GET and validated POST.
- Each register's `<id>/`: GET and PATCH with the current `version` and a reason. PATCH is a complete configuration submission, not an arbitrary partial field update. Collection PATCH and detail POST are rejected.
- Each record's `<id>/history/`: paginated GET of exact snapshots, actor, reason and timestamp. No deletion/history rewrite endpoints.

Four new tables have forced PostgreSQL RLS and minimal restricted-role grants. Composite tenant references protect child books and all event targets. Database guards require manufacturer-admin context, fixed identity, version advancement, valid annual calendar/currency and an exact append-only event. Deferred constraints require the audit event for every configuration revision. Parent-book row locks serialize child changes against deactivation. Concurrent stale revisions receive 409; a true simultaneous-write race has not yet been separately exercised for this module.

Exact journal validation helpers remain a foundation for subsequent work: 2–500 strict one-sided lines, exact Decimal cents with no silent rounding, bounded line amounts, independent total precision, exact balance and inclusive open posting periods. Annual years are separate from monthly posting periods. These helpers do not save or authorize journals.

## Verified evidence — 25 October 2026

- All 310 combined PostgreSQL application tests passed in 90.258 seconds, including 17 accounting tests at that point; the disposable database was destroyed. Two additional tests then added history pagination and raw database bypass attempts: all 19 focused accounting tests passed in 0.449 seconds (latest run also verifies a 5,000-digit book filter returns 400). A 312-test combined run is not claimed.
- Applied both accounting migrations after a verified matched backup/recovery: `platform/backups/restore_rehearsal_20261025_123511/verification.json` (113 pre-accounting tables, 812 rows, 73 forced-RLS tables, two media files, recovered-source application probe passed, scratch removed).
- Actual applied-schema restricted-role smoke passed creation, revisions, stale-version rejection, exact histories and employee denial. All fixtures rolled back; original users/password hashes unchanged; actual accounting row counts remain zero for all four tables.
- Read-only runtime security gate passed with the updated 77-table forced-RLS baseline.
- Browser acceptance on synthetic SQLite/media/users verified book creation/edit and original snapshot retention; Select2 book choices; suggested March closing date; invalid annual date rejection then successful save; 12-account second page and account revision; manufacturer branding and employee access message. Screenshot: `accounting-configuration-preview.png`. This browser fixture does not prove PostgreSQL security; separate PostgreSQL checks above do.
- JavaScript syntax, Django system checks and no pending model changes passed. The sandbox blocked the read-only migration-history connection during dry-run inspection; actual migrations and PostgreSQL tests used approved local database access.

## Journal drafts — delivered increment

Detailed balanced manual drafts are available at /journals/ with exact totals, retained immutable revision lines, safe save retries, paginated line editor/history and saved-revision viewer. See ACCOUNTING_JOURNAL_GUIDE.md for user steps, security and current verification. Full324 PostgreSQL tests passed; latest31 focused accounting tests passed after improving date-error labels. Approval, posting, balances and financial integration remain disabled/incomplete.

## Configurable journal review — 26 October 2026

Added explicit administrator-only book policies, any/all eligible reviewers, contributor separation, immutable saved-source submission, approve/reject/withdraw decisions, retained histories and journal/evidence freeze. No actual manufacturer assignments were created. See ACCOUNTING_REVIEW_GUIDE.md and the current verification record in DEVELOPMENT_PROGRESS.md. Journal approval remains distinct from ledger posting and does not create financial balances.

## Remaining development

Financial ledger read reports are now available at /financial-ledger/ with exact account statements, trial balance, retained entry/reversal lineage and paginated detail. See FINANCIAL_LEDGER_REPORTS_GUIDE.md. Posting remains disabled; no financial openings or real ledger records were generated.

Immutable ledger/reversal storage was added26 October with exact approved-source, open-year, immutable-line and permanent-review-freeze database guards. Runtime writes are denied; this is not an enabled posting workflow. See ACCOUNTING_LEDGER_FOUNDATION.md for verified coverage and the required service/API/UI/permission/reporting work.

- Employee accounting roles, confirmed financial authority, posting review and immutable posted ledger facts with database balance/transition guards and tenant references. Draft creation/edit/line/history and explicit administrator submission/approval APIs/UI are delivered as described above.
- One-time posting, safe retries, traceable reversals, account eligibility and year-close/reopen rules around posted data; monthly periods if required. No financial balances currently exist.
- Paginated journal/ledger/trial-balance reports and detailed branded forms/print/export with actual account/year choices and histories.
- Accountant-confirmed opening balances, invoice/tax requirements, valuation and source-document mappings before enabling automatic financial posting.
- Journal concurrency/permissions/restricted-role and browser lifecycle tests; fresh recovery and manufacturer acceptance after future journal changes. Fresh Ubuntu/SMTP/Redis/TLS production acceptance remains separate and unverified.
- Full discovery Rounds 1–5/four-module definitions remain unavailable. Payroll and other outstanding agreed modules remain incomplete. This setup increment is not production-readiness or tax-compliance certification.

## Final recovery verification

- Post-change matched backup/recovery verified at backups/restore_rehearsal_20261025_124324/verification.json: 117 tables/834 rows/77 forced-RLS/two media files, recovered-source application probe passed and scratch removed. All four accounting tables have zero working rows. This generic restored-source probe covers existing core/report paths; accounting mutation acceptance is the separate applied-schema rollback smoke, not claimed as a restored accounting lifecycle. Previous backups retained.

## Journal recovery verification — 25 October 2026

Final matched recovery: backups/restore_rehearsal_20261025_130942/verification.json verified 120 tables/851 rows/80 forced-RLS/two media files. Recovered-source JWT/restricted-role journal setup/create/exact-retry/edit/original-history/frontend/static checks passed, with all fixture writes rolled back; scratch database removed. All seven working accounting tables remain empty. Previous backups retained. This is the local Windows PostgreSQL cluster, not a fresh Ubuntu/disaster-host proof.

## Protected evidence increment

Journal drafts now include validated private uploads, checksum-verified downloads and permanent withdrawals with reasons, linked to a saved journal revision. Full337 PostgreSQL tests passed; read ACCOUNTING_EVIDENCE_GUIDE.md for behavior, recovery scope and remaining operational limits. Approval/posting and ledger integration remain incomplete.
