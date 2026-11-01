# Immutable ledger storage and reversal rules

This increment adds protected storage and database invariants for the remaining manual-posting workflow. It does **not** enable user posting, provide a posting API/button, create financial balances or certify an accountant's policies. The application role has SELECT only on the two new tables, no write policy, and no sequence permission. Existing journals remain database-enforced drafts.

## Implemented storage

- LedgerEntry retains the manufacturer/book/year, date/reference/narration, INR totals, exact approved review revision and its complete source/approval snapshot, actor, reason, request identifier/hash and recording time. One original entry is permitted per approved review; request IDs and case-insensitive book references are unique.
- LedgerLine retains each approved account identity/type, description, position and exact debit/credit. Every original must copy all 2–500 approved lines. Header amounts must match the source and the exact contiguous line totals. Arbitrary balanced replacement amounts are rejected too; balancing alone is insufficient.
- Originals require an active book, active open year containing the approved source date, the current approved review and unchanged active review-policy revision. Active posting accounts from the same tenant/book are independently required. Pending or superseded approvals cannot create ledger facts.
- Entries/lines are immutable. A linked reversal retains the source, swaps every original line's debit and credit, and preserves all account labels and original facts. An original can be reversed once; a reversal cannot itself be reversed. Reversal dates cannot precede the original and require an open active target year in the same book. A later open year can receive a reversal while retaining the original closed year.
- Once a review is used by ledger facts, it cannot be withdrawn, even after reversal. The existing approved-review freeze therefore permanently protects the journal and evidence. Corrections must create a separate traceable source rather than rewriting the original.
- Two additional tables have forced tenant RLS, administrator-only reads, composite tenant/book/year/review/account references and exact-source/immutability/deferred-completeness guards. Runtime financial writes are deliberately denied rather than treated as an unconfirmed default permission.

The open-year reversal rule above is a tested storage restriction, not confirmation of either manufacturer's complete close/reopen/reversal approval policy. Additional business restrictions can be implemented after confirmation.

## Verification

Eight focused PostgreSQL tests passed in0.924s, covering exact-source retention, immutable entries/lines, missing or forged line/header/snapshot rejection, pending/changed approvals, inactive accounts, closed years, exact reversals, duplicate/reversal-of-reversal prevention, later-year reversal, permanently frozen sources and restricted-role read/write/isolation behavior.

Applied-schema rollback acceptance in platform/backups/ledger_facts_runtime_smoke.py created only synthetic maintenance fixtures inside one transaction. It verified original/reversal facts, actual runtime INSERT denial (42501), tenant/employee/foreign/unscoped read isolation and actual-JWT refusal to withdraw a retained source. Every installed-model row fingerprint matched after rollback. No existing row, real ledger entry or financial permission was created; sequences can advance normally. Final complete regression passed408 PostgreSQL tests in124.534s. Matched source/database/media recovery verified128 tables/898 rows/88 forced-RLS/two media files with no pending migrations and the scratch database removed at platform/backups/restore_rehearsal_20261026_023354/verification.json. Exact restored schema/security objects and existing journal/evidence/review probes passed; the positive ledger mutation probe is the separate applied-schema test, not a restored-ledger lifecycle. The actual read-only runtime security gate accepted the88-table baseline.

No UI changed in this storage increment. Browser approval-workflow evidence belongs to the preceding review feature, not proof of a posting screen.

## Still required to finish the module

Read-only ledger entries, account statements with exact running balances and trial balance now have APIs and branded paginated/Select2 UI. See FINANCIAL_LEDGER_REPORTS_GUIDE.md. This supersedes the read-report portion of item5 below; report exports/printing/reconciliation and the posting workflow remain unfinished.

1. Confirm employee finance roles, named posting/reversal authority and contributor/reviewer separation. Implement explicit versioned permissions/policies and their immutable histories without seeding real assignments.
2. Implement a transactionally locked posting/reversal service with actor-bound idempotent retries and exactly-once ledger creation. The present unique request field is a database invariant, not a complete replay protocol or tested race guarantee.
3. Add independently guarded write policies/grants only with the verified service and configured authority. The database currently rejects application writes by design.
4. Deliver authenticated posting/reversal APIs and detailed manufacturer-branded screens with reasons, saved-source review, real errors/loading/empty states, pagination, local Select2 and retained histories. Reflect posting status consistently in journal/review/print views.
5. Implement exact ledger/account running balances, trial balance, period filters, original/reversal linkage, audit/print/export and reconciliation. Do not invent opening balances or tax compliance from an empty ledger.
6. Verify actual JWT/restricted-role posting races, retries, year/account/policy transitions, cross-tenant denial, browser lifecycle, recovered-source lifecycle and manufacturer acceptance.
7. Confirm actual account mappings/openings, tax/invoice treatment, valuation and source-document policies before automatic sales/purchase/inventory/payroll posting. Automatic posting remains disabled.

The full Manufacturing SaaS and accounting module remain incomplete. Native Ubuntu/Redis/SMTP/TLS, off-host recovery and both manufacturer pilots remain separate acceptance work.
