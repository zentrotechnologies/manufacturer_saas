# Manufacturing traceability and reconciliation reports

## Current verification status

The backend, APIs, custom frontend files and export audit are implemented. All nine focused PostgreSQL report tests passed in 1.740 seconds; the combined application suite passed 249 tests in 79.558 seconds. The actual restricted PostgreSQL role passed all four nonempty reports and audited exports, plus the employee/admin boundary, in a rollback-only manufacturing fixture.

Browser verification resumed after automatic review became available on 25 October 2026. The isolated fixture needed an explicit transaction for initial stock creation; only the preview helper was corrected. The browser then passed pagination, item/location Select2, filter/export gating, stock-to-ledger drill-down, production-source navigation, current WIP, delivery reconciliation, CSV response/export history, invalid-date rejection and employee visibility without export controls. Actual CSV bytes/hash validation is covered by backend tests; opening the downloaded file in a spreadsheet remains a manual acceptance check.

## Open the reports

Sign in with an assigned manufacturer account and choose Manufacturing reports from the workspace, or open /reports/?manufacturer=<your-slug>. The frontend uses the manufacturer's existing name, uploaded logo and color, custom HTML/CSS/JS/AJAX and local Select2.

Select the report and dates, optionally narrow item/location/lot or search, then Apply filters. Rows paginate. Changing filters disables export until they are applied, so a file does not silently use different settings from the displayed report. A CSV export reruns the applied filters against the latest committed facts, which can differ from a page loaded earlier.

## Report meanings

| Report | Date meaning | Quantities |
|---|---|---|
| Stock movement & reconciliation | Posting timestamp in the manufacturer's configured timezone; through-date is inclusive using the next local midnight as an exclusive upper bound | Opening before the start, positive stock in, positive stock out and historical closing. Current on-hand/reserved/available and production/packing holds are separately labelled live values. |
| Posted stock traceability | Immutable movement posting timestamps in the selected date range | Signed movement, recorded balance-after, item/unit/location/lot, source kind/key/reference and actor. Production/shipment/supply source references have internal links where identifiable. |
| Current material WIP | Job planned-start date selects the cohort | Current cumulative material issued minus returns, consumption and scrap, plus remaining warehouse reservations. This is not a historical WIP snapshot. |
| Dispatch & delivery reconciliation | Actual shipment dispatch date selects the cohort | Current dispatched, accepted, damaged/refused, returned-good/scrap, transit-loss, still-in-transit and unresolved-return quantities per dispatched pack line. |

Each row retains its own item unit. KG, NOS and other units are never summed into a misleading total. The reports do not infer inventory costs, financial valuation, profit, tax accounts or employee/payroll figures.

Stock reconciliation compares current on-hand against all posted movements, and current reserved against remaining production reservations plus packing holds. Differences are diagnostic; no report repairs stock or posts transactions. The historical closing is not compared to today's on-hand as though they belonged to the same time. Correlated aggregates avoid multiplying quantities through unrelated joins; each reconciliation row is evaluated in one SQL statement snapshot.

The WIP report rejects warehouse-position/lot/variance filters because it groups complete material allocations across locations. Stock variance filtering is only available for stock reconciliation. Item/location/balance identifiers must belong to the signed-in manufacturer. Date ranges are bounded to ten years and supported dates 1900–9998. Search and report-specific semantics are recorded with export history.

## Export and permissions

Manufacturer employees can read operational reports. Bulk CSV export and export history require Manufacturer Admin. A global platform superuser has no implicit manufacturer report access.

Download CSV includes all matching rows, independent of the visible page. More than 10,000 rows returns a validation error before producing a partial file or audit entry. Narrow the filters and retry. UTF-8 CSV headers are fixed by the report schema; potentially executable spreadsheet text is prefixed with an apostrophe, while trusted numeric quantities keep their signs and decimal values. Spreadsheet programs may interpret ordinary text formatting differently; the API remains the authoritative structured representation.

Every successful CSV response records manufacturer, actor, report, filters, actual row count, SHA256 of the exact response bytes and timestamp. Export history paginates and is append-only in PostgreSQL. CSV responses are private/no-store with nosniff headers. Exporting creates only this audit fact; it changes no warehouse, production or delivery facts.

## Database and evidence

- Backup before_reports_20261025_014600/database.dump verified by archive listing, 862982 bytes. Applied ManufacturingReports 0001/0002 with runtime SELECT/INSERT and sequence access only. The new export audit has forced RLS and actor/manufacturer checks; update/delete are not permitted. Existing users, hashes, memberships and sessions compared unchanged by the provisioning helper.
- Tests cover packing holds without aggregate multiplication, manufacturer-timezone midnight boundaries, current versus historical balances, issued/consumed WIP, real partial customer receipt and inspected return, tenant identifier validation, dates/unknown input/pagination, employee and platform boundaries, CSV formula safety, hash/audit records, export bound and raw restricted-role isolation.
- The actual-role rollback smoke used the existing posted production/packing/shipping fixture, verified nonempty stock/ledger/WIP/shipping reports, four CSVs and export history, employee read access and export denial. Original users/hashes compared unchanged after rollback. No real report or business fixture was intentionally committed.
- JavaScript syntax checks passed. Final real-database audit confirmed users/memberships/export-audits/stock-movements 3/1/0/0, forced RLS on export audit and runtime SELECT/INSERT only; no pending migrations/model changes. Desktop browser evidence is recorded below. Full mobile/accessibility/load/pilot acceptance and whole-application production readiness remain incomplete.

## Repeatable browser verification

First confirm the isolated port 8001 is free without stopping any user server. Run the prepared platform/backups/reports_ui_preview.py in the project's venv. It creates a new temporary SQLite database and media area with synthetic manufacturing facts, separate cookies and external email disabled; it does not target real PostgreSQL. Verify report switching, local Select2 item/location filters, stock-to-ledger links, actual source-document links, date errors, pagination, applied-filter export gating, CSV download/export history and employee read-only behavior. Save actual screenshots, stop only the confirmed preview and independently verify cleanup. Reconcile any new fixes with focused tests and update DEVELOPMENT_PROGRESS.md.

Wider production scope remains incomplete: actual Redis/SMTP operation, accounting/valuation/RMA, attendance/payroll policies, missing discovery definitions, broader reporting requirements and deployment/restore/mobile/pilot acceptance.


## Completed desktop evidence — 25 October 2026

The preview used a separate temporary SQLite/media area and cookies with synthetic production, dispatch, partial-delivery and 13-stock-position facts. No real manufacturer credentials or report data were created. Screenshots manufacturing-stock-reconciliation-preview.png, manufacturing-wip-report-preview.png and report-export-history-preview.png show actual browser results. Wide tables retain their first identity column, filters collapse for data review, and versioned CSS/JS prevent a cached pre-fix layout. The final employee view had no CSV or export-history controls; server-side denial is also tested.

QA tab25 and preview87054 were closed. An independent process/port inspection found no reports_ui_preview process and no port-8001 listener. The earlier failed preview76901 terminated before listening. Normal development servers were preserved.

A matched application/database/media recovery rehearsal was also completed locally. See RESTORE_REHEARSAL_GUIDE.md and platform/backups/restore_rehearsal_20261025_100537/verification.json. Actual Ubuntu/Redis/SMTP operation, scheduled backups and fresh-server production recovery remain pending.

## Current low-stock increment

Current low-stock review is now available in the report selector. It compares active item thresholds with current available stock across all locations, includes items with no stock positions, and supports pagination/search/Select2/admin CSV export. It has no historical/location filter and does not calculate a purchase recommendation or financial valuation. See LOW_STOCK_REVIEW_GUIDE.md for precise semantics, migration, tests and recovery evidence.
