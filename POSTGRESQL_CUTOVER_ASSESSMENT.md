# PostgreSQL inspection and proposed cutover

Inspected 23 October 2026. Target: manufacturer_erp1 at 127.0.0.1:5432.
All database inspection sessions used read-only transactions. No PostgreSQL
schema, data, credentials or application connection settings were changed.
Credentials are intentionally omitted from this report.

## Verified state

- PostgreSQL server: 16.3.
- The database contains populated legacy ERP tables, not a new empty database.
- Its 26 recorded Django migrations include the eight legacy app migrations
  present in the copied source: User/0001, Masters/0001, Purchase/0001,
  Sales/0001, inventory/0001 and Production/0001 through 0003.
- Key inspected schema features also agree with source: raw-material
  weight_per_piece, product_configuration, sales payment_status and numeric
  raw inventory quantity. Matching migration names alone is not a full schema
  equivalence or migration rehearsal.
- The platform core migrations have not been applied to PostgreSQL. The
  core_manufacturer, core_membership and core_accountsession tables are absent.
- Legacy User_user contains one account. PostgreSQL auth_user is empty.
- Local development.sqlite3 contains three auth_user accounts and the core
  tables. One active Manufacturer Admin membership is currently assigned to
  Aircare. Verify that assignment before importing it.
- No nonempty legacy/local email collision was found. Complete normalized
  identity reconciliation is still required before import.
- No PostgreSQL RLS tables or tenant/manufacturer ownership columns were found.

## Existing ERP data

| Area | Records |
|---|---:|
| Machines / moulds | 1 / 1 |
| Products / raw materials / vendors | 5 / 3 / 1 |
| Product configuration lines | 7 |
| Batch recipes / recipe materials | 5 / 6 |
| Production entries / consumption lines | 19 / 28 |
| Purchase invoices / lines | 4 / 6 |
| Sales invoices / lines | 2 / 5 |
| Customers | 1 |
| Raw-material stock ledger | 34 |
| Finished-goods ledger | 5 |
| Finished inventory balances | 3 |
| RawInventory balances | 0 |

The absence of RawInventory rows alongside populated stock ledgers reinforces
the need to reconcile the intended source of stock balances. Do not populate or
recompute balances automatically during a connection change.

## Authentication implications

The legacy account has a PBKDF2 password hash and also a populated plaintext
textPassword field. The plaintext field must not be copied to the platform.
Plan a password reset/remediation for that identity before production use.
Eight legacy User_usertoken rows exist; do not import those bearer tokens.

No database foreign keys point to legacy User_user. auth_user is referenced
by the standard auth join tables and Django admin log. This does not prove
there are no application-level references: createdBy/updatedBy strings and
legacy code paths still need review when mapping UUID users to platform IDs.

## Proposed safe cutover sequence

1. Confirm which manufacturer owns the existing ERP records, or identify them
   as disposable/test data. Do not guess based on product names or websites.
2. Take a PostgreSQL logical backup plus relevant uploaded-media backup and
   verify a restore into a separate rehearsal database. The earlier SQLite
   backup is not a backup of manufacturer_erp1.
3. On the restored database, compare complete schemas, constraints and the
   migration graph. Run the working copy's migration plan first. Expect the
   core tables to be added while legacy migrations/tables remain intact;
   verify this expectation instead of faking or deleting migration history.
4. Import the three SQLite users with their existing Django password hashes
   and reviewed manufacturer memberships. Use explicit identity mappings,
   transactions and duplicate checks. Do not copy content-type IDs, permissions,
   sessions or JWT registry rows blindly across databases.
5. Reconcile the one legacy UUID identity. Preserve its mapping and actor
   references; import only approved account fields. Do not enable insecure
   legacy authentication APIs or copy plaintext passwords/tokens.
6. Establish tenant ownership for the legacy ERP data, add tenant constraints
   and PostgreSQL RLS, and refactor the business routes before enabling their
   use by Barge Cranes and Aircare.
7. Validate counts, document totals, stock reconciliation, login, one-device
   JWT behavior, permissions and cross-tenant tests on the rehearsal copy.
8. Freeze writes for the final cutover, make fresh database/media backups,
   repeat the verified import and configure the working copy's private .env.
   New platform accounts and migrated ERP records must be verified before
   reopening writes. Keep rollback application/database/media versions aligned.

## Configuration boundary

The working copy remains on platform/development.sqlite3. It reads DATABASE_NAME,
DATABASE_USER, DATABASE_PASSWORD, DATABASE_HOST and DATABASE_PORT from .env or
the environment; its signing-key variable is DJANGO_SECRET_KEY. Do not switch
these settings until the rehearsal and account import are complete.

The old source directory remains untouched. PostgreSQL legacy business tables
remain untouched. The immediate unresolved requirement is ownership of the
existing ERP records; connection credentials alone cannot establish that.
