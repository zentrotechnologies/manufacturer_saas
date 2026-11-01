# Email sign-in, password recovery and security activity

Implemented 24 October 2026. This is a verified authentication milestone, not completion or production sign-off for the whole Manufacturing SaaS.

## What you can test

Restart the normal development server and hard-refresh. The manufacturer's existing login link now offers password sign-in, **Sign in with email code**, and **Forgot password?** Both sign-in methods issue the existing JWT, replace the previous device session and respect manufacturer membership/subscription restrictions. OTP is an alternative to password sign-in, not mandatory two-factor authentication.

1. Open your manufacturer's login page. Enter a username or assigned email and request a code.
2. Use the six-digit code from the verification message in the browser that requested it. The screen shows expiry and resend countdowns. Codes expire after five minutes, permit five incorrect attempts and can be consumed once. A resend replaces pending codes for the same account, browser and purpose.
3. For recovery, choose **Forgot password?**, request a recovery code, then enter it with a new password and matching confirmation. Normal password-strength checks apply; the new password must differ from the current password.
4. A successful reset revokes old JWT sessions and every pending email code. It does not sign you in automatically; use the new password afterward. Password sign-in and successful OTP sign-in also invalidate pending email codes.
5. After sign-in, open **Sign-in & recovery activity**. Each manufacturer user sees only their own events, using their company branding. Platform superusers can inspect the account security audit without gaining manufacturing-business access. Tables paginate at 10/25/50 and method/row controls use local Select2.

Suspended, inactive, future-period, expired and unpaid-overdue manufacturers cannot use OTP or recovery to bypass their access block. Eligibility is checked when requesting a code and again before consuming it. The global platform login remains available for eligible platform administrators.

## Local email delivery

The default development backend writes email messages to a **local temporary outbox**, not a real inbox. The UI explicitly identifies local test delivery. It does not reveal a code in an API response, application page, audit table or log message.

For manual local testing, open `%TEMP%\zentro_manufacturing_email` in File Explorer after requesting a code. Read the newest message for your assigned account. These files contain authentication secrets: keep them private. They live outside the project/OneDrive working directory and are not served by any application route. No local message is created for an unknown, ineligible, missing-email or ambiguous-email account.

To inspect the configured outbox location without printing a code:

```powershell
python manage.py shell -c "from django.conf import settings; print(settings.EMAIL_FILE_PATH)"
```

The existing three users and their credentials were retained. A metadata-only audit found no case-insensitive username/email collision groups, no cross-account username/email collisions, and one account without email. That account retains password sign-in; an administrator must assign its actual unique address before email-code delivery can work. No address was invented or silently changed.

## Production delivery remains pending

Production requires explicit `IDENTITY_EMAIL_ENABLED=1`, a configured SMTP backend/host, an actual sender address, and TLS or SSL. Supply host, port, account credentials and sender through the private environment configuration; do not commit credentials. File/console/memory backends do not enable production OTP. SMTP availability flags are configuration gates, not proof of actual delivery or sender-domain verification.

The branded email includes the manufacturer's name, colour, sender display name and inline uploaded logo when readable; it falls back to the name when no usable logo exists. The platform-wide SMTP account remains the transport. Per-manufacturer mail-domain configuration is not implemented.

No live email, SMS, external message or paid service was used during this milestone. Real SMTP delivery, sender/domain configuration and recipient acceptance must be verified before launch. Background email queues and notifications/Celery/Redis remain separate pending work; this implementation sends synchronously with a transport timeout.

## Security and operational behaviour

- Public authentication APIs require CSRF and accept explicit named fields only. Clients cannot choose a destination address separate from the account's assigned email. Unknown, inactive, suspended, missing-email and ambiguous identities receive the same generic code-request response; transport exceptions are never exposed.
- Codes use a cryptographic random generator and salted password hashes. Challenge IDs are random UUIDs, bound to a separate HttpOnly browser cookie, purpose and current credential fingerprint. Email, password and global account-active edits invalidate old proof; membership lifecycle controls remain pending. Login codes cannot reset passwords or be moved to another browser.
- Email requests allow three per normalized identifier per 15 minutes, at least 60 seconds apart, plus 20 per source IP per 15 minutes. Verification allows 60 per source per 15 minutes and five wrong codes per challenge. Password sign-in allows ten attempts per identifier and 60 per source per 15 minutes. Limits include failures and return HTTP 429 with Retry-After. These are current operational defaults, not confirmed workforce capacity requirements.
- Source IP comes from REMOTE_ADDR. Trusted reverse-proxy handling, shared-network capacity tuning, retention/cleanup and production load tests remain pending. Arbitrary forwarded headers are not trusted.
- Three private authentication tables use forced PostgreSQL RLS. Challenges and rate buckets require an explicit transaction-scoped authentication operation; ordinary tenant/platform queries cannot read their hashes. Audit rows are append-only for the runtime role. Account owners see their own activity and platform administrators see audit metadata; neither endpoint returns codes, password hashes or browser identifiers.
- Expected authentication failures commit only their rate/attempt/audit state. The transaction middleware's narrow exception permits designated authentication HTTP 400/429/503 responses. Ordinary failed business requests and unexpected HTTP 500 errors still roll back. Do not reuse this exception for business workflows.
- User locks serialize password sign-in, OTP and recovery; challenge locks prevent concurrent reuse. New credentials are rechecked after locking, closing a concurrent-password-reset sign-in race. Both OTP and password methods keep one active JWT session.
- The unused Django built-in account-reset routes were removed so they cannot provide a second, inconsistent recovery path. The custom login/logout routes remain; Django's platform-only maintenance admin retains its own session authentication.
- New-account API checks reject cross-account username/email collisions. Full database-wide canonical identity enforcement, globally unique mobile profiles, administrator reset/lifecycle controls and employee reactivation/manager approvals are still pending. Legacy collision tests intentionally remain to prove authentication fails closed; no database email-uniqueness constraint is claimed.

## Verification evidence

- **192 full-suite PostgreSQL tests passed in 58.383 seconds**, including 31 identity tests. Three focused PostgreSQL revocation/timestamp tests then passed in 1.427 seconds; three isolated SQLite signal/recovery tests passed in 2.463 seconds. Coverage includes CSRF, hashing/browser/purpose/single-use, expiry, five persistent failures, resend limits, malformed inputs, missing/shared/whitespace email handling, inline logo/file email, password strength/matching/reuse, old-session revocation, subscription changes, history privacy/pagination, raw-role RLS and a two-connection one-code race.
- Actual restricted `zentro_manufacturer_app` role passed failed-attempt persistence, OTP sign-in/replay rejection, recovery and old-token revocation with in-memory email. Every disposable fixture/password change was rolled back. Existing real credential hashes compared equal before and after.
- Browser passed manufacturer-branded code request, wrong-code feedback, successful OTP sign-in, security history and Select2 method filtering/empty state. Recovery request and blank new-password/confirmation form were inspected; final password reset was exercised through API tests and the rollback smoke, not submitted through the browser. An old cached login script was identified and fixed with a versioned asset URL. Local-test delivery warnings were checked on the final preview.
- Screenshots: `email-code-login-preview.png`, `identity-security-preview.png`, `password-recovery-preview.png`. All browser data/code messages were synthetic and isolated in temporary SQLite/media with separate JWT/browser cookies and in-memory mail. No test code is returned by the real API.
- Backup archive `platform/backups/before_email_identity_20261024_145849/database.dump` verified with pg_restore --list, 698031 bytes. Applied Identity 0001/0002/0003 and explicit minimal runtime grants. Full restore rehearsal remains pending.
- Final real-database audit: no pending migrations/model changes; three forced-RLS identity tables; no challenges or disposable identity users; three original users. Two existing rate buckets and one security-audit record were retained rather than deleted. JavaScript syntax checks passed.

Subsequent People and EmployeeRequests milestones now deliver unique mobile/canonical identities, employee lifecycle, administrator resets, reporting managers and any-one captured-manager request approvals. See PEOPLE_WORKFLOW_GUIDE.md and EMPLOYEE_REQUESTS_GUIDE.md. Accounting/RMA/valuation, the missing discovery scope, reports, notifications/background jobs and full operational/pilot/deployment acceptance remain unfinished.


## Final credential-revocation hardening

A PostgreSQL credential-change trigger now permanently revokes JWT sessions and pending codes on password, email or active-state edits, including direct administrator/database updates. It records a credential-change audit fact without inventing an actor or source address. Its trusted fixed-search-path owner and revoked public execution were verified. The trigger is ordered after Django auth 0012 and avoids a column-specific trigger dependency that would block fresh auth schema migrations. SQLite previews use a tested signal equivalent.

Subscription decisions now revoke pending proofs as well as sessions, with shared user-first lock ordering. Suspending and restoring access cannot revive an old code or token. Global platform administration stays available, while explicitly tenant-scoped platform challenges are invalidated. Employee membership lifecycle/reactivation and admin-reset product flows were subsequently delivered in People; see PEOPLE_WORKFLOW_GUIDE.md.

Backup before 0003: platform/backups/before_credential_revocation_20261024_234945/database.dump, 715015 bytes, archive listing verified. Actual restricted-runtime OTP/recovery smoke was repeated with suspend/restore proof rejection; all fixtures rolled back and real credential hashes remained equal. There are no pending migrations or model changes. QA server 13045 was stopped and independent process/port inspection confirmed no identity preview process or port-8001 listener. Browser tabs 20/21 were closed; normal user tabs and development servers were preserved.
