# Saved journal draft printing

## Review and print

Open a saved journal and choose **Print saved draft**, or choose **Print R0/R1/...** beside a revision in journal history. Each link selects that exact saved revision. Unsaved form edits are not included. The preview is read-only and performs no accounting posting or financial-data mutation.

The page shows the manufacturer logo/name/profile, journal reference and saved revision, entry date, book/currency and selected revision's financial year, recorded actor/time, narration, all saved account names/descriptions/debits/credits, exact totals and revision reason. A prominent **DRAFT — NOT POSTED** label and internal-review notice remain in the document. If a newer saved revision exists, the warning is also inside the printable document.

Company profile/logo, book label and user display name are current display configuration; the footer states this. Journal amounts, narration, account names and reason are retained saved data. Financial-year dates are looked up from the selected revision's permanent year identity, not the journal's newer selected year. Supporting documents remain in their separate evidence register; files are not embedded into this printed line-revision copy.

The screen table uses10/25/50-row pagination and local Select2. Totals always include every saved line. Printing restores every retained row, repeats table headings and hides screen controls; it does not print only the currently visible screen page. The page requests A4 portrait margins and avoids splitting ordinary rows. Oversized descriptions and physical page layout still depend on the browser/printer. Choose **Print saved draft** to open the browser's print dialog; use the browser's print/save options. No automatic printing, subscription or external print service is used.

The app print button remains disabled until the selected data and configured logo load. Missing/unauthorized revisions show an error and disable printing. No fallback silently substitutes the latest revision. Reauthenticate and reopen the saved revision if the session expires. Browser-native printing and already viewed data remain under the user's control; the label is not a cryptographic document signature.

## Structure and permissions

- Read-only API: `/api/Accounting/<tenant>/journals/<id>/revisions/<version>/`. GET/HEAD only, authenticated manufacturer-admin membership and tenant RLS; private/no-store responses. Employee accounting roles remain pending. Platform-only and other-manufacturer accounts do not bypass these checks.
- Frontend: `/journal-print/?manufacturer=<slug>&journal=<id>&version=<n>`, separate Frontend_Accounting view and plain HTML/CSS/JavaScript. Existing saved/history links provide the parameters.
- Sources: `Accounting/journal_views.py`, `templates/Accounting/journal_print.html`, `static/platform/journal-print.js`, `journal-print.css`. No model/schema changes.
- INR grouping uses exact string/BigInt formatting. No floating-point conversion of saved monetary values or recalculation from current account records.

## Verified —25 October2026

- Full343 PostgreSQL application tests passed99.713s (session92156 exit0/testDBdestroyed), including five saved-revision tests. One additional maximum-amount test was then added; all six focused tests passed0.379s (session99838 exit0). A344-test combined run is not claimed.
- Tests prove R0 retains its narration/account names/financial year after R1 changes them; current display-profile labels are explicit; missing versions return404 without fallback; write methods are405; employee, foreign, platform-only and anonymous access is denied; actual restricted-role reads are scoped. Large split amounts preserve exact string totals19999999999999999.98.
- Applied working-schema restricted-role rollback smoke passed historical/header/year/name changes, exact large values and employee denial. All enabled-model counts, original users/password hashes and working-media hashes were preserved. No real financial record or file was created.
- Initial SQLite preview could not represent the maximum-size Decimal fixture, so precision/browser acceptance moved to a fresh, uniquely named PostgreSQL scratch database. Preparation used migration ownership; the web preview then used normal settings and only restricted credentials. Its actual role flags and82-table runtime gate passed. Only synthetic users/manufacturer/journals/logo were seeded; the working database was untouched. Scratch ownership/OID recorded for guarded cleanup.
- Browser acceptance verified actual history **Print R0** link, manufacturer/logo, correct R0 narration and financial year despite currentR11, newer-revision warning and draft label;12-line second screen page,25-row Select2 change, exact Indian-grouped large totals beyond JavaScript's safe integer range; missing-version error and employee access error with disabled print button. Screenshot: journal-print-preview.png.
- DOM/CSS checks confirmed12 saved rows remain present when only two are screen-visible, print override restores off-page rows, and table headings repeat. No browser PDF-emulation capability was available; OS print dialog, generated PDF/physical page breaks and actual printer output were not exercised. Those remain user acceptance, not claimed complete.
- JavaScript and Django checks passed. Accounting approval, ledger posting/balances, reversal/export and other overall business/production requirements remain incomplete. No production-readiness or approval certification claim.

Final recovered-source verification and scratch cleanup are recorded below after completion.

## Saved-revision recovery and cleanup —25 October2026

Final matched recovery at backups/restore_rehearsal_20261025_180430/verification.json verified122 tables/863 rows/82 forced-RLS/two original media files, no pending source migrations. Restored-source saved R0 print data, no-store header, paired frontend and asset path passed, alongside journal/evidence lifecycles. Scratch recovery DB removed. Separate PostgreSQL browser preview DB was removed after exact recorded name/OID and no-active-connection checks; no forced disconnection or working DB change.
