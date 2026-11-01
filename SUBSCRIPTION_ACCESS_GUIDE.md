# Subscription and manufacturer access

Implemented 24 October 2026 in PlatformAccess / Frontend_Access. This milestone does not make the entire application production-ready.

## Open the screens

Restart the normal development server and hard-refresh. Sign in with your existing Zentro platform account, then choose **Subscription & access** in the sidebar or open `/access/`. Select Barge Cranes or Aircare using the searchable manufacturer control. The manufacturer register also links to each workspace's subscription screen and shows its effective access status.

A signed-in Manufacturer Admin can view their own subscription, invoices, settlements and history. Their screen uses their manufacturer's name, colour and logo. They cannot change their subscription, issue charges or record payments. Employees cannot read billing records. Platform administration does not grant access to manufacturing business records.

## Existing local pilots and new manufacturers

The two existing manufacturers were retained as **Local pilot**. No contract dates, subscription prices or real invoices were invented. This mode works only when Django DEBUG and ALLOW_LOCAL_PILOT_ACCESS are both enabled. It fails closed in production. A new manufacturer starts **Pending subscription setup**, including when created directly through PostgreSQL; creating an administrator does not enable access by itself.

Before production, the platform administrator must enter each manufacturer's actual agreed plan name, start and expiry, with a reason identifying the agreement. Dates in the browser are entered and displayed in the operator's local time and stored as timezone-aware timestamps. The configured interval includes its start and excludes its end.

## Access decisions

1. Select the manufacturer and review its account state, configured mode, period and effective access status.
2. Choose active for an explicit agreed period, manual suspension, or pending setup. Active access requires both dates, an expiry after the start, and a plan name. A reason of at least ten characters is required.
3. Save. Concurrent edits are rejected; reload before retrying. The previous and new decisions remain in history. Manufacturer sessions are revoked, requiring a fresh sign-in.
4. An inactive manufacturer remains blocked even if its subscription is active. An expired/future period or manual suspension is not resolved merely by recording payment. Any unpaid overdue issued subscription invoice blocks the manufacturer even within an otherwise valid period.

Login, existing JWT sessions, tenant APIs and PostgreSQL business-table RLS enforce access. Expiry and overdue checks run on requests and database access; they do not depend on a background timer. Platform administration remains available so Zentro can resolve the problem. The separate Django maintenance admin accepts platform superusers only; a manufacturer staff flag cannot bypass these controls.

## Subscription charge and receipt workflow

1. Record the actual agreed description, amount, currency, payment due timestamp and terms as a draft. A draft does not affect manufacturer access. References are generated per manufacturer; request identifiers prevent duplicate creation.
2. Review and correct the draft. Issue it with a reason. Issuing freezes its description, amount, currency, due time and notes. If its due time has already passed and it is not settled, access is immediately blocked.
3. Record an actual offline receipt with amount, time, bank/receipt reference and verification reason. Future receipt times, excess amounts and stale versions are rejected. The platform does not contact a bank, charge a card or send an invoice email.
4. Partial settlement leaves overdue access blocked. Full settlement restores eligibility only if every other access condition is satisfied. Users must sign in again after a recorded change.
5. To correct an erroneous receipt, select its unreversed original record. Reverse the full original amount, with a correction time no earlier than that receipt, reference and reason. Each receipt can be reversed once. The original stays visible; reversal does not refund money. An overdue outstanding balance blocks access again.
6. An incorrect invoice can be voided only after its net settlement is zero. A void is retained in history, cannot be reissued and does not create a refund. Record a new draft for corrected terms.

Registers support search, status filters and 10/25/50 pagination. Receipt lookup uses paginated local Select2 controls. Settlement and history tables paginate independently. All writes retain actor/reason snapshots. Posting locks the manufacturer and invoice; deferred PostgreSQL checks reconcile the receipt ledger to the cached settled amount and enforce tenant-matched references. Payment and history facts have no normal update/delete permission.

## Verification and deployment limits

- Full PostgreSQL suite: **161 tests passed in 44.830 seconds**, including 18 access tests and a two-connection competing-receipt test. Only one simultaneous receipt using the same version succeeds; the other returns a conflict. Existing ERP tests use explicit licensed test fixtures, with no production bypass.
- Actual restricted runtime role passed overdue issue → partial settlement → full settlement → correction reversal in a rolled-back transaction. All five access tables have forced RLS. Direct term tampering, settlement-cache tampering and cross-tenant audit references are tested.
- Isolated desktop browser passed draft/issue, partial/full receipts, overdue branded login rejection, correction reversal, corrected receipt, unchanged-period access decision and manufacturer-branded read-only view. Separate SQLite database, media folder and cookie were used. Screenshots: subscription-blocked-login-preview.png, subscription-settlement-preview.png, subscription-manufacturer-preview.png.
- Backups before application: `platform/backups/before_subscription_access_20261024_141354/database.dump` (651610 bytes, before either access migration) and `before_subscription_access_20261024_141428/database.dump` (675330 bytes, after empty schema creation, before security/backfill). Archives were checked with pg_restore --list; full restore rehearsal remains pending.
- Applied PlatformAccess 0001/0002 and explicit minimal runtime grants. The first security/backfill attempt rolled back because existing rows queued deferred FK events before ALTER TABLE. Security installation now precedes backfill; retry completed successfully. No existing user, manufacturer business record or credential was replaced.
- The privileged, fixed-search-path licence helper needs a trusted migration owner with RLS-bypass capability. This was verified locally. Normal runtime remains NOSUPERUSER/NOBYPASSRLS. Provision/reconciliation trigger functions revoke public execution. Production provisioning must reproduce these ownership and grant requirements.
- Subscription records are not a statutory tax-invoice generator or general ledger. Plan tariffs, legal/tax formats, actual agreement dates and external delivery credentials require real configuration. No payment integration, automatic collection, financial refund, billing notification or recurring invoice scheduler is claimed.
- OTP/recovery, employee lifecycle/manager approvals, Celery/Redis, financial accounting, reporting and full pilot/mobile/accessibility/load/deployment acceptance remain outstanding. No production deployment was performed.

QA cleanup: both subscription browser test tabs and the isolated preview server were closed. Independent process/port inspection confirmed no remaining subscription preview process or port-8001 listener. Normal development servers were preserved.
