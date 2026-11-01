# Manual journal drafts — controlled testing

## Available behaviour

Manufacturer administrators can open **Journal drafts** from their workspace or `/journals/?manufacturer=<slug>`. The page uses the manufacturer's logo and colours, existing appearance/navigation controls and local assets. Employee accounting roles remain unconfirmed; employee and platform-only accounts cannot access the journal APIs.

A journal is currently a **balanced draft only**. Saving never posts a ledger, changes stock valuation, creates a payment or updates an invoice. Explicit administrator reviews are available through the linked review page; posting, reversal and ledger/trial-balance reports remain unfinished. PostgreSQL also prevents changing the status to posted. No real financial configuration or journals were seeded.

## Prepare a journal

1. Configure an active INR book, an active open April–March financial year, and accountant-approved posting accounts in **Accounting setup**. Grouping accounts cannot receive lines. There is no generated sample chart or opening balance.
2. Select **New journal**. Choose the book and financial year using the searchable dropdowns. Enter an entry date within that year, a reference unique within the book, and detailed narration of at least 10 characters. The book is permanent after the first save; the reference, selected year/date and narration can be revised with history.
3. Enter between 2 and 500 lines. Select an active posting account from the same book for every line. Enter one positive debit or credit, with the other side zero; add an optional detailed description. Repeated accounts and split amounts are allowed. Descriptions use multiline fields. Remove/add lines as needed, keeping at least two.
4. Enter exact rupees/paise with at most two decimal places in the form. The page calculates totals across all line pages using integer paise, with Indian grouping. A one-paise difference blocks saving. The API independently uses Decimal and rejects fractional-cent rounding, NaN/infinity, negative/float/bool amounts and malformed lines. Database constraints and audit guards independently enforce one-sided finite stored values and a contiguous balanced revision.
5. Enter a reason of at least 10 characters and save. The response confirms a draft revision, not an accounting posting.

Registers, editable lines, history and saved-revision line tables all have pagination. Register and editor page sizes are 10/25/50; history and saved-revision lines show 10 per page. Line changes survive switching editor pages. Register filters include book, reference/narration and entry-date range; account/year choices are filtered to eligible records on the server. Every select uses local Select2, with remote paginated lookups where appropriate.

## Edit and inspect history

Open a draft, edit its header/lines, provide a reason and save. The current version is required; a competing saved edit returns 409 instead of overwriting it. Header, account code/name snapshots, lines, totals, actor and reason are retained for every revision. Earlier lines cannot be rewritten or deleted. If an account is subsequently renamed, its previous journal snapshots retain the earlier name. An inactive/grouping account must be replaced before saving a new revision; old records remain readable. An inactive book or closed/inactive selected year prevents new saves.

Choose **View saved revision** to inspect the original header, narration, all saved lines and totals without replacing the editable draft. Earlier revisions remain drafts; this is not a posted ledger history.

## Interrupted saves

Each new save uses a browser-generated UUID. While its outcome is uncertain, the page preserves the exact request in memory and locks editing, sign-out and the back button. Choose **Retry the same save**: the same request acknowledges its original revision without duplicating the journal or event. Reusing that identifier with changed data returns 409. If a later revision exists, the page loads the current revision after acknowledging the earlier save.

Keep the page open until the retry resolves. Pending requests are not stored in browser storage, so closing/crashing the browser loses the in-memory retry payload. If that happens, sign in and search the register/reference before creating another journal. A duplicate reference in the same book is rejected, but this does not replace user review after an interrupted session. If a save is acknowledged but its subsequent refresh fails, the page requires reopening from the register before further editing.

## API and database structure

- Backend: `platform/backend/Accounting/journal_serializers.py`, `journals.py`, `journal_views.py`, models and migrations 0003/0004.
- Frontend: `platform/frontend/Frontend_Accounting/`, `platform/templates/Accounting/journals.html`, `platform/static/platform/journals.js`.
- `/api/Accounting/<tenant>/journals/`: paginated GET; validated POST with UUID, header, reason and complete lines.
- `/journals/<id>/`: GET and complete draft PATCH with current version and a fresh UUID for each changed save.
- `/journals/<id>/history/`: paginated read-only revision snapshots. No delete or posting endpoint exists.
- Three new forced-RLS tables, restricted-role grants and composite manufacturer/book/year/account references. Journal lines are immutable per revision; deferred revision FKs and required-audit guards prevent incomplete saves. Exact snapshots must match the current header/lines/totals. Account, book and year locks preserve eligibility during a save. Request advisory locks and permanent request uniqueness serialize retries.

## Verification — 25 October 2026

- 31 accounting tests passed, including draft creation/edit, split 0.10+0.20=0.30, exact retry/conflict/stale retry, strict inputs, closed years/account eligibility, tenant/employee/platform restrictions, retained names, register/history pagination, raw database imbalance rejection and immutable lines/audits. Real two-thread restricted-role races proved one journal for simultaneous identical saves, and one winner/one stale response for competing edits.
- Full 324-test PostgreSQL application suite passed in 105.688 seconds (session41653, exit0, disposable database destroyed). After improving closed-year/date error labels, all31 accounting tests passed again in5.013 seconds (session49459); no repeated full-suite claim for that message-only adjustment.
- Applied Accounting.0003/0004 after verified pre-change matched backup/recovery `platform/backups/restore_rehearsal_20261025_125558/verification.json` (117 tables,77 forced RLS, scratch removed). Actual applied-schema restricted-role rollback smoke passed retry/edit/history and employee denial. Original users/password hashes unchanged; all seven accounting tables remained empty.
- Browser synthetic SQLite/media/users verified 12-journal register page2; 12-line editor pages with an unsaved edit retained across pages; saved edit; 13-revision history page2; original revision viewer and its line page2; three-line split totals, one-paise imbalance rejection, deliberately lost successful creation response, locked retry and acknowledgement of R0 without duplication (one matching reference), then R1 description edit. Screenshot `journal-draft-preview.png`. These browser fixtures do not prove PostgreSQL isolation; the separate PostgreSQL tests do.
- Pending-request storage, actual browser crash/network conditions, physical/mobile-device acceptance and accountant/manufacturer acceptance remain unverified. No production-readiness or tax-compliance claim.

## Supporting documents

Saved journal drafts now support protected PDF/image evidence, paginated registers, immutable upload/withdrawal facts, integrity-checked downloads and exact action retries. See ACCOUNTING_EVIDENCE_GUIDE.md. Files are linked to a saved revision; they are not included retroactively in earlier journal-event snapshots.

## Saved draft printing

Print saved draft and revision-specific Print R... links now open a manufacturer-branded, read-only saved-revision preview with exact INR amounts, clear draft/newer-revision labels and paginated screen/all-line print styles. See JOURNAL_PRINT_GUIDE.md for behavior and verification limits.

## Remaining accounting work

Explicit administrator review/approval is now available; see ACCOUNTING_REVIEW_GUIDE.md. Confirm final accounting maker/approver/poster roles, year-close/reopen rules around posted balances, actual account mappings/opening balances, tax/invoice treatment and valuation. Implement immutable posted ledger, one-time posting/reversal, ledger/trial balance, reconciliations, export and source-document integration with their security/concurrency/browser tests. Automatic sales/purchase/inventory/payroll posting remains disabled. Broader application scope remains incomplete.

## Journal recovery verification — 25 October 2026

Final matched recovery: backups/restore_rehearsal_20261025_130942/verification.json verified 120 tables/851 rows/80 forced-RLS/two media files. Recovered-source JWT/restricted-role journal setup/create/exact-retry/edit/original-history/frontend/static checks passed, with all fixture writes rolled back; scratch database removed. All seven working accounting tables remain empty. Previous backups retained. This is the local Windows PostgreSQL cluster, not a fresh Ubuntu/disaster-host proof.
