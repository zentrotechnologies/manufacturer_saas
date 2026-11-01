# Returning to a module after sign-in

Opening a protected module can send the browser to sign-in with a next parameter. Successful password or email-code sign-in now returns to that known frontend page, retaining query parameters and fragments. If no safe page is supplied, the normal workspace destination is used, including the manufacturer selected on a branded login page.

The server only accepts existing frontend routes. External/scheme-relative URLs, backslashes, control characters, encoded paths, dot segments, unknown paths, API endpoints, Django admin and login/logout loops are rejected as destinations. This navigation choice never grants membership or business permissions; each target page and API still enforces access. It does not restore an unsaved form or bypass subscription checks.

Password login retains its existing top-level redirect and now includes the same redirect inside its data envelope, which the shared login frontend actually reads. Email-code verification accepts next separately from verification inputs and applies it only after successful token issuance. Recovery does not redirect into a signed-in session. Login JavaScript forwards the requested destination for both sign-in methods.

Verification covers safe paths/query/fragment preservation, malformed/external/privileged destinations, real password login and the OTP response view boundary. The OTP return-view test mocks the verification service; the existing full identity suite separately exercises actual code authentication and its security checks. Browser verification uses synthetic local data with external email disabled. No live user, business schema or migration is changed.

Browser evidence: a password login with next=/commercial/?manufacturer=packing-test returned directly to that commercial register. A branded login with a scheme-relative external next value stayed on the local manufacturer workspace. Screenshot login-return-preview.png records the successful commercial destination. Synthetic preview only; no real email was sent.

Full implemented-app PostgreSQL suite:358 tests passed102.730s after this change.


## Session-expiry links across modules —26 October2026

All19 module scripts now use shared auth-navigation.js for their expired-session redirects or explicit Sign in again links. Recognized manufacturers keep branded sign-in; known platform contexts use global sign-in. The current URL path, query and fragment become an encoded next value, independently validated by the existing backend. Invalid manufacturer slugs use global sign-in; an oversized URL omits next so the normal workspace fallback remains available.

This preserves URL context such as report type or a saved journal print revision. It does not restore unsaved form contents, an editor selected only in JavaScript memory, an in-memory pagination position, a pending action or a selected upload. No passwords, tokens, action payloads or draft form contents are saved to browser storage or replayed. Journals keep their explicit sign-in link and uncertain-request handling rather than auto-retrying a write.

Six Node built-in tests check URL encoding, platform/manufacturer boundaries, saved revision preservation, oversized URLs and script order across all dependent templates. Run node --test helpers/test_auth_navigation.cjs from platform. Changed shared/module scripts passed syntax checks. Existing backend authentication/destination checks passed35 tests in16.849s; full-suite results are recorded in DEVELOPMENT_PROGRESS.md.

Browser proof used two synthetic SQLite preview tabs: signing out in one revoked the other's session; the next report request opened branded login with the report URL, and successful password sign-in returned to the selected low-stock report. This is not equivalent to proving every module's browser lifecycle or unsaved-edit recovery. Screenshot:session-expiry-signin-preview.png.

Final26 October verification: full378 PostgreSQL tests passed111.861s, plus six separate Node checks. Matched source recovery verified at platform/backups/restore_rehearsal_20261026_012604/verification.json with122 tables/864 rows/82 forced-RLS/two media files, no pending migrations and scratch removal.
