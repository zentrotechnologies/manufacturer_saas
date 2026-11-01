# Financial ledger reports — controlled testing

Manufacturer administrators can open **Financial ledger** from their workspace, accounting setup, journals or review pages. It uses the manufacturer's logo/colours and existing appearance/navigation controls. Employee finance roles remain unconfirmed; employee and platform-only accounts cannot read the APIs. These reports do not grant posting permission.

## Use the reports

1. Choose one accounting book using local searchable Select2. Inactive books/accounts remain selectable for historical reading.
2. Select **From** and **Through** dates and apply. The initial form proposes 1 April through today; this is a report range, not a claim that a matching financial year or opening balance has been configured. The API requires explicit dates and book.
3. **Ledger entries** shows retained originals and reversals, narration, exact debits/credits and links to entry details. Both facts remain visible on their own dates. A linked reversal can fall outside the selected period; its date is shown rather than removing the original from an earlier report.
4. **Account statement** requires an account from that book. Opening is the net of retained earlier ledger lines. Every period split line contributes to the running balance, including lines on preceding pages. Positive balances are debit (Dr), negative are credit (Cr); closing includes the opening and all period movements. Statement rows cannot be searched away because hiding lines would obscure the running balance.
5. **Trial balance** shows current chart labels/type/active/posting flags, opening net, period debits/credits and closing net. Choose balances/period activity or all configured accounts, including unused/grouping accounts. Use **Account statement** to inspect a selected account's retained original labels.
6. Search limits visible entry/trial rows. Summary totals always cover the complete selected book/date range, including accounts hidden by search or the zero filter. The page states this distinction. The balanced indicator compares all-account opening debit/credit, period debit/credit and closing debit/credit separately.
7. All tables have 10/25/50 pagination, including saved entry lines. Entry details retain reason/actor/time/source-review revision, original/reversal linkage and a link to the exact source journal print revision. The source print is not a posted voucher or a tax invoice.

Edits to filters require **Apply filters**. Pagination uses the applied report scope; changed filters disable report paging until applied. Newer read responses supersede older ones; a failed report is hidden with a retry message. URLs retain report selections and selected entry for manual re-login/deep links. No forms or tokens are stored/replayed by this page.

## Accuracy and scope

Reports use only immutable LedgerEntry/LedgerLine records. Draft journals, approved reviews, commercial totals, inventory movements and supplied-but-unposted openings are not financial ledger facts. An empty report does not establish a zero opening balance or certify complete accounts. Application posting remains disabled and no real ledger rows or openings have been seeded.

Each report obtains financial rows, opening/period/closing totals, filtered counts, running balances and clamped pagination in one PostgreSQL statement snapshot. Separate pages are separate live snapshots; a future backdated posting between page requests could change later running balances. This is not a saved audit report/export. Date ranges may cross financial years; no closing journals or income-account resets are invented.

All amounts remain PostgreSQL numeric/decimal and decimal strings in JSON; the browser uses BigInt/string formatting for Indian grouping, never binary floating-point arithmetic. Trial/master/actor labels are current where stated; saved entry and statement line labels are frozen. Original and reversal facts both remain retained. Reports require PostgreSQL and existing manufacturer-admin tenant/RLS checks. Endpoints are GET/HEAD/OPTIONS only with private no-store responses, strict filters and duplicate-filter rejection:

- `/api/Accounting/<manufacturer>/ledger/entries/`
- `/api/Accounting/<manufacturer>/ledger/entries/<entry-id>/`
- `/api/Accounting/<manufacturer>/ledger/statement/`
- `/api/Accounting/<manufacturer>/ledger/trial-balance/`

## Verification

- Initial eight PostgreSQL report tests passed1.305s; complete416-test regression passed118.609s. Final nine focused tests, including 12-line saved-entry page2 and forbidden write methods, passed1.403s. These overlap; no417-test complete run is claimed.
- Actual JWT/restricted-role applied-schema rollback helper verified entries, exact statement closing, balanced trial, saved-entry read and existing financial-write denial/source freeze, with all original installed-model row fingerprints unchanged after rollback.
- A uniquely owned isolated PostgreSQL preview used the actual restricted runtime role and passed the88-table security gate. Synthetic browser checks covered14 entries/page2, original/reversal details, local Select2,14 chart accounts including zero rows/page2, search-to-account drill-down, statement paging and exact large-amount opening/reversal/closing values. A layout check caught and corrected split fractional digits on long amounts. Screenshot financial-ledger-preview.png is synthetic.
- Final matched recovery passed at platform/backups/restore_rehearsal_20261026_025159/verification.json:128 tables/898 rows/88 forced-RLS/two media/no pending migrations; restored financial-report probe passed and scratch removed. Temporary preview stopped, tab47 closed and its separate owned database removed after exact OID/zero-connection checks. Further details are in DEVELOPMENT_PROGRESS.md. The recovered-source probe includes synthetic approved ledger source seeded only by the scratch maintenance connection, followed by actual-JWT/runtime report queries and frontend/static checks, all rolled back.

Still incomplete: configured finance permissions, safe posting/reversal services and write APIs/UI, financial voucher/report print/export, reconciliation, confirmed openings/mappings/tax/valuation, mobile/load/manufacturer signoff and native production services. The full application remains incomplete.
