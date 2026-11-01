# Existing ERP audit and SaaS migration proposal

Historical audit/proposal from the initial review. Implementation has since progressed; use DEVELOPMENT_PROGRESS.md and MORNING_HANDOVER.md for current verified state and remaining limitations.

Date: 23 October 2026. Source: `D:\Manufacturer\manufacturer_erp`.

## Verdict and scope

Reuse this project as an ERP domain and UI foundation, subject to substantial security and data-model refactoring. It is not ready for multiple manufacturers. This is a static source audit, not a certification of working features. No source files were changed, application started, dependencies installed, database connected, emails sent, or migrations executed.

The available requirements cover discovery Rounds 6–8 and final validation. Rounds 1–5 and the substantive prior assistant blueprints were unavailable; their four-module definitions and detailed business rules must be supplied before claiming full eight-round compliance. The ERP subdomains listed below must not be assumed to be the four agreed SaaS modules.

## Inventory

| Area | Existing implementation | Disposition |
|---|---|---|
| Project | One Django project; backend and frontend apps; WSGI/ASGI entry points | Retain modular monolith, simplify imports and configuration |
| Identity | User, Role, UserToken, Menu, RolePermissions, UserPermissions, EmailOTPVerification; Customer also lives here | Rebuild authentication/authorization; move customer ownership into ERP domain |
| Masters | Vendor, RawMaterial, Machine, Mould, Product, ProductConfiguration/BOM | Reuse concepts; add ownership, constraints and validation |
| Purchasing | Invoice and lines; stock ledger receipts | Refactor posting, arithmetic and stock locking |
| Sales | Invoice and lines; finished-stock deductions | Refactor posting, validation, locking and reversal handling |
| Production | Batch recipes, batch materials, production entries and consumption logs | Reuse workflow concepts; validate material/rejection/WIP rules |
| Inventory | RawInventory, ProductionInventory and raw/finished stock ledgers | Reconcile competing balance sources; strengthen transactional integrity |
| Dashboard | Summary and analytics views | Repair field mismatches and placeholder output |
| APIs | Seven backend URL groups, predominantly GenericAPIView and POST-based operations | Preserve useful contracts where practical; centralize access control and validation |
| UI | Seven frontend areas; Django templates, AJAX, sidebar, invoice screens and spreadsheet export | Retain useful screens; remove demo/legacy content and add role/module/branding controls |
| Settings | PostgreSQL through environment variables; local media; SMTP; development defaults | Separate local/production settings and secrets |
| Dependencies | Large pinned requirements file including DRF, PostgreSQL driver, Gunicorn, PDF/Excel and unrelated integrations/desktop packages | Build minimal direct dependency set and reproducible lock after compatibility review |
| Migrations | Initial sources for six data apps plus two Production follow-ups; stale compiled histories also present | Compare actual database migration history before any schema change |
| Tests/deployment | Fourteen tests.py files contain only scaffolding; no Celery or deployment automation found in inspected source | Add mandatory security/transaction tests and deployment/restore procedures |

The root SQLite file is zero bytes. Settings point to PostgreSQL; this folder does not establish where the real database or uploaded media resides. No applicable AGENTS.md was found in the project or its immediate parent.

## Priority findings with evidence

### Critical: authentication and access

1. `backend/User/views.py`, `setnewpassword`: accepts email and new password without authentication or a verified, single-use recovery grant. A separately successful OTP response does not authorize this endpoint. Replace the entire recovery protocol before exposure.
2. `backend/User/models.py`, User.textPassword, and password-change/reset code store plaintext passwords. `backend/User/serializers.py` exposes all fields in UserSerializer and CustomUserSerializer, including password-related fields. Use explicit output fields and write-only password input; remove plaintext storage and plan resets/credential remediation for existing users.
3. Business views such as `backend/Sales/views.py:26`, `backend/Purchase/views.py:26`, and `backend/Production/views.py:35` have no authentication or permission declarations. No REST_FRAMEWORK default permissions are configured. These inherit DRF's permissive defaults; merely importing an authentication class does not apply it. Audit every route including reports, exports and customer creation.
4. `backend/User/views.py`, roleupdate, requires authentication but does not enforce manufacturer-admin or action-level authority. Menu permission records are not adequate server-side authorization.

### Critical: manufacturer isolation

5. Business and identity models have no manufacturer foreign key. TrackingModel supplies timestamps and actor strings, not ownership. Object lookups, lists, reports and foreign-key inputs are unscoped. There is no tenant middleware or PostgreSQL RLS policy migration in the inspected source. Adding a manufacturer selection to the UI cannot secure this.
6. Machine, mould, product and invoice identifiers are globally unique. Convert relevant business uniqueness to tenant-scoped constraints while retaining the agreed global identity uniqueness. Foreign-key ownership must also be enforced, including child lines and bulk operations.

### High: sessions, OTP and configuration

7. `backend/User/jwt.py` checks token registry membership, but does not recheck user status/isActive; signed tokens from createtoken have no exp claim. Login invalidates tokens per Web/Mobile source, permitting both categories concurrently. Frontend login labels itself Mobile. This does not satisfy one-device access or immediate deactivation.
8. Email OTP uses random.randint, stores plaintext OTP, has no visible attempt/resend throttling, and is not consumed on success. Expiry exists, but validation returns only a success flag. Email delivery exceptions can still result in an OTP-sent success response.
9. Settings contain hard-coded application/SMTP secrets, DEBUG=True, wildcard hosts and permissive frame configuration. Secrets should be moved to protected configuration and rotated if used. Secret values are deliberately omitted here. Local media is wired through Django's development serving helper without per-document authorization.
10. A custom AbstractBaseUser model exists, but AUTH_USER_MODEL is absent from settings. Its email/username/mobile fields also lack required global uniqueness. The source imports DRF authtoken models without registering that app. Resolve identity integration and import/startup behavior in an isolated copy before designing migrations.

### High: ERP correctness

11. Sales checks and changes stock without row locks. Duplicate product lines are checked individually before posting. Returning an error Response after earlier writes inside transaction.atomic does not itself roll back those writes: duplicate lines or late failures can leave a partial invoice. See `backend/Sales/views.py:77–162`.
12. Purchase receipt balances derive from the latest ledger entry without a common balance-row lock. Production locks some existing rows, but shared-material and first-entry paths still need concurrency review. Inventory balance models lack one-row-per-owned-item constraints.
13. Float quantities and float monetary calculations mix with Decimal fields. Standardize precision, units and rounding. Purchase total_weight is currently assigned total quantity without conversion.
14. ProductionEntry.clean contains batch/product and rejection validation, but creation directly uses objects.create without invoking that validation. Nullable relationships are dereferenced. WIP checks are commented out; get_current_wip subtracts piece counts from kilograms. Consumption is based on accepted quantity, so scrap/rejection material treatment needs explicit business confirmation. Rounded prechecks differ from later deductions and can return after writes.
15. Dashboard summary references produced_quantity/rejected_quantity, while the actual model defines finished_qty/rejected_qty. This will fail when iterating populated production data. One analytics endpoint returns an empty response.

### Migration, frontend and maintenance concerns

16. Initial migration headers identify Django 5.2, while requirements pin Django 4.2.7. This proves environment drift, not necessarily migration failure. Compiled migration names show older histories absent from source; they are not usable migration evidence. Obtain the live django_migrations table and schema before selecting an upgrade path.
17. Templates and frontend views make HTTP calls back into the same app using a hard-coded loopback base URL, often without timeouts. Helpers expose bearer tokens to templates. Replace internal HTTP hops with shared services where possible and use browser sessions for template flows.
18. Legacy service-provider/payment references, missing template references, duplicate users_list definitions and demo sidebar links remain. Branding/company details and email senders are global. Four frontend apps are URL-included but absent from INSTALLED_APPS; verify intended registration rather than assuming this alone breaks plain views.
19. TrackingModel is not a detailed audit log: it lacks immutable events and before/after values. No subscription enforcement, scheduled suspension, manager approvals, geofenced attendance or tenant branding infrastructure was found.

## Comparison with recovered agreement

| Agreed requirement | Assessment |
|---|---|
| One Django project with separate apps; templates and APIs | Direction matches; app boundaries, authorization and feature completeness need work |
| Core + basic four modules + complete ERP | Existing ERP slice is useful; full ERP acceptance criteria and other module definitions remain unverified |
| Django filtering plus PostgreSQL RLS | PostgreSQL configured; both isolation layers missing |
| Password and email OTP, unique identity, one device | Partial legacy implementation; security and schema redesign needed |
| Manufacturer Admin alone reactivates employees | Not reliably enforced by current action permissions |
| Any assigned manager can approve | No corresponding approval workflow found |
| Expiry blocks manufacturer login; unpaid invoices suspend after due date | No platform billing/access state machine found; ERP trading invoices must remain separate from SaaS billing |
| Super Admin sees configuration only | Requires explicit platform/tenant separation and tests |
| White-label, responsive sidebar, fixed role dashboards, dark/light, English | Reusable template shell; tenant branding and role/module navigation require implementation and browser verification |
| In-app/email notifications; local protected files | SMTP and local media exist; notification lifecycle and protected file access missing |
| Celery/Redis; daily backups; Ubuntu/Nginx/Gunicorn/PostgreSQL | Partial stack references only; operational setup and restore validation missing |
| Manual testing plus mandatory automated security checks and pre-release backup | Only test scaffolding found |

## Proposed architecture and implementation sequence — approval required

1. **Establish a reproducible baseline.** Preserve original source, Git revision, sanitized configuration, database and media backups. Work in a separate approved copy/branch. Rebuild dependencies, verify imports and routes, and document existing workflow behavior against a restored database. Do not regenerate or fake migration history.
2. **Build the platform core.** Add manufacturer, global identity, tenant membership, tenant roles, module entitlements, branding, workplace, subscription/billing state and immutable audit events. Decide the custom-user migration path before changing auth tables. Keep platform configuration access distinct from manufacturer business access.
3. **Secure all entry points.** Centralize session/API authentication, default-deny permissions and action policies; implement single-use recovery/OTP grants, rate limits, globally unique normalized identity and immediate session revocation. Manufacturer-admin reactivation and any-one-manager approvals require explicit atomic transitions and audit events.
4. **Migrate ownership.** Add nullable manufacturer IDs, classify global versus owned tables, backfill only verified pilot-manufacturer rows, and validate cross-table ownership. Apply non-null/foreign-key/tenant-unique constraints only after reconciliation. Child records, reports, files, jobs, exports, management commands and admin actions must use the same ownership rules.
5. **Enforce RLS.** Use a non-owner application database role without bypass privileges, transaction-scoped tenant context and fail-closed behavior when context is absent. Apply read/write policies and cross-tenant relationship checks, including worker tasks. Avoid tenant state leaking through pooled connections. Platform support must not obtain business-data bypass access.
6. **Stabilize ERP.** Move posting into shared services used by templates/APIs. Validate complete input before writes; use Decimal precision and unit conversions; lock stable inventory balance rows in consistent order; ensure idempotent posting and rollback on errors. Preserve immutable stock movements with reversal entries and validated document lifecycle rules. Repair dashboard/report calculations.
7. **Complete release scope.** Confirm ERP acceptance criteria, then finish masters, purchase, production, stock, sales and reports. Add the agreed basic features of each of the four SaaS modules once their definitions are available. Module-by-module implementation can still target a release containing all four basics and complete ERP.
8. **Prepare pilot operations.** Add Celery/Redis for email, notifications, suspension and backup orchestration. Recheck active access on every protected request so expiry/suspension cannot be bypassed by an existing session or delayed job. Configure Ubuntu/Nginx/Gunicorn/PostgreSQL, TLS, protected media, logs and monitored backups. Validate locally with automated checks and take a verified backup before each deployment.

## Data migration and cutover controls

- Inspect a sanitized restored PostgreSQL database: table counts, schema, migration records, user/password formats, duplicate identities, orphan relationships and financial/stock totals.
- For a live legacy system, prefer a separately built target schema with explicit import mappings if the identity or migration histories cannot be safely reconciled. Choose in-place migration only after proving the upgrade path on a restore.
- Preserve legacy IDs or maintain mapping tables. Verify balances and customer/vendor invoice totals; do not silently recompute historical posted values using new rounding rules.
- Normalize identity with a reviewed duplicate-resolution list, eliminate plaintext password fields, and require resets where credentials are unsafe. Do not copy legacy bearer tokens.
- Import manufacturer masters before documents and lines, then production/consumption and inventory movements according to verified dependencies. Associate files with tenant ownership and restrict their serving paths.
- Rehearse end to end; record counts, sums, relationship checks and exceptions. Freeze writes during final extraction/cutover, take database/media backups, reconcile again and enable the pilot only after sign-off.
- Rollback must restore the matching application, database and media snapshot. Once new writes occur, reconcile/export them before restoring an older snapshot to avoid silent data loss.

## Acceptance gates before pilot

- Two-manufacturer tests prove isolation for list/detail/create/update/delete, foreign keys, reports, exports, files, bulk paths and jobs; raw SQL tests prove RLS with the actual application role and missing tenant context.
- Authentication tests prove no unauthenticated business access, no credential serialization, single-use recovery, OTP expiry/replay/attempt controls, single-device revocation and immediate deactivation.
- Permission tests prove employee/admin/platform boundaries, admin-only reactivation, module entitlements and atomic any-one-manager approval.
- Access tests cover exact expiry/due-date boundaries, unpaid suspension, renewal/reactivation and already-open sessions. Confirm authoritative timezone and whether any grace period exists; do not invent one.
- ERP tests prove all-or-nothing posting, concurrent sale/receipt/production behavior, duplicate-line validation, retries, rejection consumption, unit conversion and ledger reconciliation.
- Deployment checks include clean install, migration rehearsal, static/media configuration, email delivery, scheduled jobs, backup restore and rollback rehearsal. Conduct manual responsive/branding and role-dashboard checks with the pilot manufacturer.

## Remaining inputs and decisions

1. Rounds 1–5 or the complete agreed blueprint, especially names and scope of the four business modules.
2. Whether this ERP is live; actual PostgreSQL/Django/Python versions; sanitized database schema and migration history; location/volume of uploaded media. No production credentials are needed for planning.
3. The definition of complete ERP, including returns/cancellations, payments, costing, accounting and historical document rules.
4. Material units, WIP, scrap/rejection consumption and rounding rules; tenant invoice numbering and ownership of existing records.
5. Subscription invoice timezone, due-date boundary and reinstatement rules; approved branded sender/domain arrangements.

Approval should cover the baseline and platform/ERP refactor direction before implementation. This document is the reviewable proposal; no code changes have been made.
