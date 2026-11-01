# Working-copy conventions and database location

## What changed and why

The first increment diverged from the original ERP by putting the core app at
project root, mixing frontend handlers with APIs, and using application sessions.
That has now been corrected for the enabled platform code. The original source
at D:/Manufacturer/manufacturer_erp is still untouched.

## Active structure

    manufacturer_erp/
        settings.py          environment, database, apps, middleware, DRF defaults
        urls.py              project URL includes
        platform_urls.py     compatibility import of active project routes
    backend/core/
        models.py            manufacturers, memberships, workflows, orders, token registry
        views.py             platform JSON APIs and authentication endpoints
        business_views.py    order tracking APIs
        serializers.py       explicit manufacturer and account validation
        common.py            shared bounded pagination
        renderers.py         ERP-style data/response JSON format
        jwt.py               userJWTAuthentication, token issue and validation
        middleware.py        JWT identity for frontend requests
        urls.py              backend API routes
        migrations/          original core app label and migration history preserved
    frontend/Frontend_Core/
        apps.py
        views.py             custom HTML page responses; no business-data queries
        urls.py              frontend URL routes
    templates/
        Authentication/platform_login.html
        Dashboard/platform_workspace.html
    static/platform/         CSS, JavaScript, local Select2 and jQuery

Each future business module should use the existing project's separate backend
app, frontend app, URL include, serializer and template conventions. Backend
permissions and tenant filtering remain mandatory even when the frontend hides
actions. Avoid wildcard imports, plaintext passwords and self-HTTP calls between
frontend and backend. AJAX calls the backend directly with the authenticated JWT.

Unused legacy apps, templates, assets and route inventory are archived under
backups/source_cleanup_20261026_115444 rather than kept in the active source tree.
The original ERP source directory remains untouched.

## Authentication and responses

POST /api/User/login accepts JSON username/password. The response follows the
ERP convention: data contains token/username/user_id; response contains n/msg/status.
The browser stores the token in an HttpOnly cookie rather than localStorage.
An expiry, issuer, audience and unique token identifier are validated. The database
registry permits only one current login token for a user, and active user status
is checked on every request. POST logout revokes the token and clears the cookie.
Cookie writes require CSRF. Signing in with an admin maintenance session alone
does not authenticate application APIs. Production requires a private signing key,
TLS, PostgreSQL isolation and the remaining deployment hardening.

All DRF JSON responses use:

    {"data": ..., "response": {"n": 1, "msg": "...", "status": "success"}}

For lists, data contains results/count/page/pages/page_size. Error responses use
n=0, status=error and an errors object, retaining actual HTTP 400/401/403/404/409
status codes. Authentication redirect metadata remains at the response root for
the browser login/logout flow. Existing session-named API paths are compatibility
aliases for JWT endpoints, not a second session authentication mechanism.

## Where users are stored

Current status, 23 October 2026: the private .env selects PostgreSQL
manufacturer_erp1. Three platform accounts, two manufacturers and their
configuration were imported from SQLite after a verified backup/restore rehearsal.
All 26 legacy ERP test tables are unchanged. The pre-cutover development.sqlite3
copy is archived under backups/source_cleanup_20261026_115444.
See ../POSTGRESQL_MIGRATION_COMPLETED.md.

Unless DATABASE_NAME is configured, the active database is:

    platform/development.sqlite3

Tables:

- auth_user: all currently created application users, including Zentro superuser,
  manufacturer admins and employees. Passwords are Django hashes.
- core_membership: manufacturer association, role and membership activity.
- core_manufacturer: manufacturer configuration.
- core_accountsession: current token identifier and revocation state; no raw JWT.

The original custom backend/User model is not the enabled user schema. Replacing
AUTH_USER_MODEL after data exists requires an explicit migration. Existing local
accounts have been preserved instead of replacing tables.

Copy .env.example to .env only when configuring an environment. The environment
reader matches the original project's django-environ approach. PostgreSQL uses
DATABASE_NAME/USER/PASSWORD/HOST/PORT. Setting these changes the connection; it
does not import local users or legacy business data. PostgreSQL cutover must
reconcile old migrations, user identities, membership ownership and data first.

A SQLite backup was taken under backups/ before applying core.0002_accountsession.
The move to backend/core preserved the app name core, so existing table names and
migration identities were unchanged. The backup folder is ignored by Git.

## Validation

24 tests cover platform/manufacturer authorization, pagination, account creation,
password validation, CSRF, JWT expiry and tampering, logout revocation, one-device
login, inactive users and separation of Django admin sessions from application APIs.
The subsequent PostgreSQL cutover passed the same 24 tests on PostgreSQL.
Core tables were added to manufacturer_erp1; legacy business tables were unchanged.

## Active manufacturing modules — current milestone

The active backend/frontend app pairs now include Commercial, ManufacturingMasters, ManufacturingEngineering, ManufacturingSupply, ManufacturingProduction and ManufacturingFulfilment. Each has explicit tenant API routes and a separate frontend route serving custom HTML with local CSS/JS/AJAX, JWT/CSRF and manufacturer branding. Legacy business apps remain disabled.

Production posts raw-material issues and accepted finished output through the supply ledger. Consumption classifies issued WIP without decrementing warehouse stock twice. Packing links confirmed sales-order lines to quality-accepted output and stock balances, checks aggregate commitments and holds stock until unpacking or controlled shipment dispatch. Supply and production/packing use the same tenant lock for allocation. New tables use forced PostgreSQL RLS and tenant composite references.

The full implemented suite now passes 249 PostgreSQL tests. Production and packing have restricted-runtime rollback smokes and isolated desktop browser evidence. Controlled shipments/delivery and exception returns now extend ManufacturingFulfilment; the wider platform/employee/accounting scope and production operations acceptance remain pending. See the root milestone guides and current handover for evidence and limits.

Shipment detail, transit, delivery, returns, loss, evidence and history APIs live in ManufacturingFulfilment/shipping_views.py with explicit inputs and services. /shipments/ uses its separate custom HTML/CSS/JS. Logistics facts are append-only; shared supply locking serializes allocation/posting, and deferred SQL reconciliation checks dispatched/received/lost quantities and accepted return movements. Order production capacity credits only evidenced transit loss/returned scrap from its own output, while good returns remain reusable stock.


## Subscription access enforcement

PlatformAccess / Frontend_Access add /api/Access/<tenant>/... and /access/ with explicit inputs, transactional services, manufacturer-branded read-only billing and platform-only administration. Five forced-RLS tables store access periods, subscription invoices, immutable receipts/correction reversals and audit history. A fixed-search-path privileged licence helper checks actual periods and unpaid overdue invoices; the existing business RLS helper now incorporates this condition. JWT sign-in/session resolution and tenant membership also enforce it. Existing local pilots require DEBUG and ALLOW_LOCAL_PILOT_ACCESS; new manufacturers default to blocked setup. Platform maintenance administration is superuser-only. SQL ownership/grants, backup and verification limits are documented in ../SUBSCRIPTION_ACCESS_GUIDE.md.


## Email identity and security activity

Identity / Frontend_Identity add explicit CSRF-protected anonymous challenge/verification endpoints, a protected paginated security-event API and /security/ custom UI. The existing branded login supports password, email code and recovery without changing JWT transport. Three forced-RLS tables hold hashed browser/purpose-bound challenges, locked rate buckets and append-only audit metadata. Private operation context restores on exit; ordinary tenant queries cannot read code hashes. Expected auth 400/429/503 responses preserve attempt counters through a narrow transaction-middleware flag; unexpected errors and business failures still roll back. User/challenge lock ordering serializes consumption/reset/session issuance. Default development mail uses a temporary local file backend; production mail requires explicit SMTP configuration. Legacy built-in reset routes are disabled. See ../EMAIL_IDENTITY_GUIDE.md for verified evidence and outstanding canonical/mobile/admin lifecycle requirements.


## Employee identity, lifecycle and approvals

People / Frontend_People adds /api/People/<tenant>/... and /people/. Private global Identity.Contact and canonical Identity.Identifier protect normalized username/email/mobile namespaces. Additive backfill provisions empty work profiles without inventing employment facts. Reporting assignments are acyclic and historical; manufacturer-admin-only lifecycle decisions revoke tokens/proofs and end reporting relationships. Native membership administration is read-only. Platform account assignment explicitly reuses only an unassigned normal account and preserves credentials.

EmployeeRequests / Frontend_Requests adds /api/Requests/<tenant>/... and /requests/ with five forced-RLS tables: configurable types, owner requests, immutable revision approvers, request events and type configuration events. Tenant composite foreign keys protect every business reference. Private drafts become frozen submissions with current policy/manager snapshots. A captured manager must still be assigned and active to approve/reject; any one can decide. Manufacturer row serialization and request-only row locking prevent competing decisions; version checks reject the loser. Rejected/withdrawn requests reopen as new drafts without rewriting old decisions. Approved requests are final records; no attendance, payroll or accounting transaction is implied.

PostgreSQL request guards freeze identity/submitted values and snapshots, enforce allowed transitions, require valid manager capture, and deny history mutation/deletion. Runtime INSERT RETURNING reads authorize the new owner directly; a stable helper querying the same table cannot see the new row in the insert statement snapshot. Locks use of=('self',) to avoid requesting update access to admin-only joined type rows. Both issues were found and corrected by the actual restricted-role smoke. Separate frontend HTML/CSS/JS/AJAX provides pagination and local Select2 throughout.

Latest combined evidence: 224 PostgreSQL tests (including concurrent two-manager decisions), actual runtime rollback smokes and isolated browser employee submission/manager approval/type configuration/privacy checks. Full business scope and production operations acceptance remain incomplete.


## Durable notifications and scheduled work

Notifications / Frontend_Notifications adds /api/Notifications/<tenant>/... and /notifications/. Request audit events enqueue recipient-specific immutable notices and optional delivery jobs inside the existing transaction, never through a synchronous broker dependency. Five forced-RLS tables store recipient preferences, preference history, inbox notices, delivery jobs and append-only attempts. Source-event/membership/notice/delivery references have tenant composite constraints. Recipient selection and current assigned email/opt-in are checked at enqueue; source access, membership/subscription, current email and opt-in are checked again before send.

Internal worker_scope grants queue-only access, restores its transaction-local flag and does not bypass business source RLS. Claim commits a bounded lease before I/O; completion compares the lease. Expired/ambiguous sends become uncertain and require an audited manual retry with duplicate-risk acknowledgement. Confirmed nonacceptance backs off up to eight attempts per cycle. Total attempts survive manual retry. No delete policies exist; notice read acknowledgement is one-way. SMTP is at-least-once with explicit uncertainty, not an exactly-once promise.

The Celery app uses Redis configuration, JSON-only payloads, a dedicated queue and a periodic durable-outbox scan. No PII or email contents are published in task arguments. A DEBUG-only file-delivery command supports local development without an installed Redis service; it is not a replacement for the agreed production Celery/Redis setup. The actual Celery worker was tested over local memory transport, and database/source operations under the actual restricted role. Real Redis/Ubuntu/SMTP operational validation remains pending. See NOTIFICATION_WORKFLOW_GUIDE.md in the root.


## Reports and local recovery evidence

ManufacturingReports / Frontend_Reports adds four read-only operational report families and tenant-admin CSV exports with immutable audit/count/checksum records. Correlated SQL aggregates reconcile stock and holds without join multiplication, preserve item units and explicitly separate historical posting periods from live reservations/WIP. The full suite passes 249 PostgreSQL tests; actual restricted-role and desktop browser paths passed. See MANUFACTURING_REPORTS_GUIDE.md.

A guarded local recovery verifier snapshots database state, archives code/media, restores a separate scratch database and validates exact row digests, schema/security, runtime privileges, sequences, source/media hashes and recovered-source API/frontend/logo behavior. The working DB is never a restore target; scratch cleanup validates name and OID. Current evidence covers 110 tables/793 rows, 70 forced-RLS tables, 79 sequences, 786 source files and two active uploaded files. Production host/secret/broker/mail and coordinated scheduled-backup acceptance remain pending. See RESTORE_REHEARSAL_GUIDE.md.

## Shared navigation and role mapping —26 October2026

All custom application pages use the canonical grouped menu returned by
`/api/workspace/navigation/`. Menu definitions live in backend/core/navigation.py;
API/module permissions live in backend/core/permissions.py. Page-specific buttons
remain within the content area, with their original validation and handlers.
The sidebar scrolls independently, preserves its scroll position and highlights
the active route/view. Branding preserves dashboard view/filter query parameters.

| Role | Menu and actions |
|---|---|
| Platform Super Admin | Eight platform entries: overview, manufacturers, manufacturer accounts, workflow configuration, company branding, subscriptions and security. No automatic access to manufacturer business data. |
| Manufacturer Admin | Twenty-six default grouped entries for their own manufacturer. Business writes remain subject to document state, approvals and accounting posting authority. Employee administration is allowed; creating manufacturer administrators remains platform-only. Subscription records are read-only. |
| Employee | Eighteen default entries: permitted manufacturing reads, people/reporting within assigned scope, own attendance/requests/notifications/security. Finance, company branding and subscription administration are absent. Manufacturing writes and bulk report exports remain denied. |
| Assigned reporting manager | Uses their existing membership role. Employee/request services restrict additional visibility and approvals to assigned reporting lines and requests; the menu does not confer general approval authority. |

Direct API requests independently enforce membership, active company/access,
module roles, record-level rules and PostgreSQL tenant isolation. Menu visibility
never grants authority. Missing/inactive/foreign memberships fail closed. Custom department roles are explicitly configured by the Manufacturer Admin as described below; no unconfirmed financial authority is granted.


## Company grants and manufacturer-owned roles

Roles & permissions at /permissions/ implements two separate controls:

1. Zentro selects a manufacturer and edits Company entitlement (View, supported Manage and report Export). The company cannot expand that grant. Existing companies retain the previous platform baseline until Zentro explicitly saves an entitlement; no real grants were seeded by migration.
2. Manufacturer Admin creates, renames, revises or deactivates company-owned custom roles and assigns one role to each employee membership. Role permissions must be a subset of the current company grant. The two built-in role tabs remain available for narrowing Admin/Employee defaults. A custom assignment replaces Employee module defaults; it does not union with those defaults.

Effective access is recalculated from active membership, active custom role, current company ceiling, module action guards, record scope and licensing on every request. Revoking a company grant immediately limits all roles without rewriting their retained history. A reduced ceiling clips the editing matrix; saving a later role revision retains the available subset. Re-enabling a grant may restore retained role choices unless the Manufacturer Admin saved a narrower revision. Deactivation removes custom business access while preserving Overview and personal account security. Clearing an assignment restores the built-in Employee policy.

Supported custom Manage actions cover order tracking, masters, commercial documents, engineering, purchasing/stock, production, packing and shipping. Custom report Export is available. Financial mutations and company/employee/workplace/request/notification administration remain restricted to existing authority; unsupported Manage cells are unavailable. View access does not override employee own-record scope, assigned reporting lines or explicit finance review/posting policies. Items/materials and parties share the Masters group. This matrix does not split Manage into separate Create/Edit/Approve/Post/Cancel permissions.

Zentro does not inherit business access and cannot write manufacturer-owned custom roles or employee assignments. Manufacturer Admin cannot create platform privileges or delegate company-administration authority through a custom role. Existing administrators remain company owners for permission management and employee reactivation.

ManufacturerEntitlement, ManufacturerRole and immutable PermissionChange add forced tenant RLS, minimal runtime grants, exact snapshots/reasons, version checks, same-company role assignment FK, employee-only assignments and required audits. A per-company advisory transaction lock serializes entitlement/role/assignment changes; stale role revisions and assignments return409. Operational RLS recognizes active operational role assignments while preserving all existing row/actor predicates; module/action authorization is enforced separately in endpoints. Personal/managers' record rules remain unchanged.

Existing RolePermissionPolicy/Event retain the original built-in-role narrowing history. Both history sources are paginated. All permission responses are private/no-store. All forms are custom HTML/CSS/JS/AJAX with local Select2; no Django-admin screens are needed for this workflow.
