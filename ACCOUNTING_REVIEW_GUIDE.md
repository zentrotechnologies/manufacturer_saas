# Saved journal reviews

Manufacturer administrators can open **Journal reviews** from their workspace or journal draft. This is a controlled draft-review workflow, not a posted ledger. No real policy, reviewer assignment, chart, opening balance or financial posting has been seeded.

## Configure explicitly

1. Open **Review policies** and search for an accounting book using local Select2.
2. Explicitly choose enabled/disabled, any-one/all assigned reviewers, and independent/contributor review. No choice is inferred as the manufacturer's accounting policy.
3. Select up to 20 active manufacturer administrators and enter a reason of 10–2,000 characters. Save. Changes retain complete policy snapshots, including reviewer names, and require the current version.
4. Independent review excludes the journal creator, everyone who saved a journal revision, the submitter and uploaders of active evidence on that saved revision. At least one eligible reviewer must remain. All-mode requires every remaining eligible reviewer, not excluded contributors.

Employee finance roles and final prepare/approve/post separation remain unconfirmed. Current access uses the existing Manufacturer Admin boundary. Platform superusers have no business-data bypass. A policy permitting contributors is an explicit configuration choice, not an accountant-approved default.

## Request, decide and correct

1. Save a balanced journal draft in an active book and open active financial year. Open its review link and enter a submission reason.
2. Submission captures the exact journal revision, active evidence metadata/checksums, contributing user IDs, eligible reviewer identities and immutable policy revision. Pending and approved reviews freeze the journal and evidence, including direct database writes under the runtime role.
3. Assigned active administrators review frozen lines, evidence and the saved-revision print. Record approve/reject with a reason. Any rejection ends the request. Any-one approval or all required approvals changes the review to approved. It does not change journal status from draft or post money.
4. Any active manufacturer administrator can withdraw a pending or approved request with a reason, including after a policy change or year closure. Previous votes and history remain. Rejected/withdrawn requests do not freeze source editing.
5. Save a new journal revision or revise the policy before resubmitting the same previously reviewed source. The same journal revision/policy pair cannot create repeated review records. A changed/disabled policy blocks decisions on older pending requests; withdraw and resubmit under the current rule. Deactivated reviewers cannot vote; administrators must resolve their assignments.

Book/year closure blocks submission and decisions, while preserving withdrawal. Current account labels and policy changes cannot rewrite captured journal/account/reviewer evidence. Policy history, review register, frozen lines and decision history are paginated. Every select uses the bundled local Select2 library.

## Retry and security behavior

Submission and decisions use actor-bound request identifiers and optimistic versions. Exact retries return their recorded outcome without another review/vote/event; changed payload or actor conflicts. Concurrent votes based on the same version require the losing reviewer to refresh before deciding. An interrupted save retains its exact request in browser memory and freezes changes until the same retry confirms the result. Browser reload/sign-out does not persist or replay unsaved forms, tokens or reasons.

Four additive tables have forced tenant RLS, minimal grants, composite tenant/book/revision references, immutable source snapshots and append-only audit records. Deferred constraints require an exact event for every policy/review revision. Ordinary writes use transactions and book/policy/year/journal/review locks. The database still enforces draft-only journals; there is no posted ledger, reversal or automatic source-document posting.

## Verification and remaining limits

- Final complete regression: 400 PostgreSQL tests passed in128.305s, including14 review lifecycle/security tests, two separate-connection restricted-role review races and two exact restore-normalization tests. Six separate Node navigation/dependency checks passed.
- Applied-schema acceptance used actual JWT and zentro_manufacturer_app without superuser/BYPASSRLS, exercised policy/submission/exact retries/two-person approval/freeze/withdrawal/history/foreign and employee denial, and compared every installed-model row fingerprint after rollback. Existing rows were unchanged; sequences may advance normally.
- Isolated synthetic SQLite browser acceptance verified manufacturer branding, 12 frozen lines/page2, uncertain submission retry, both independent approvals, withdrawal/history and 13 policy revisions with page2/Select2 rule change. This does not establish PostgreSQL browser concurrency, load/mobile acceptance or real company policy approval.
- Source/database/media recovery now also probes available review APIs and frontend under actual JWT/restricted role in the restored scratch database. See the latest verified report in DEVELOPMENT_PROGRESS.md; a failed rehearsal is never a verified backup claim.

Still required: confirmed employee finance roles and authority, immutable posted ledger/one-time posting/reversals, trial balance and reconciliation, actual approved account mappings/openings, tax/invoice treatment and inventory valuation, manufacturer acceptance, native Ubuntu/Redis/SMTP/TLS and off-host recovery. The full application goal is incomplete.
