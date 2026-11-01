# Tenant isolation milestone — 23 October 2026

## Implemented

- PostgreSQL migration core.0003_business_rls enables and forces row-level
  security on core_workorder and core_orderevent.
- Requests establish transaction-local user/manufacturer context only after
  checking active manufacturer membership. Missing context denies business access.
- Policies verify the active user, membership and manufacturer. A forged
  manufacturer context without matching membership is insufficient.
- Employees can read their manufacturer's orders; only Manufacturer Admins can
  insert/update them. Orders cannot be deleted through the runtime role.
- Event inserts must reference a visible order and the authenticated actor.
  Events cannot be edited or deleted by the runtime role.
- Zentro application superuser status provides no business-data RLS bypass.
- Tenant context expires on transaction completion; explicit tenant_scope supports
  future background tasks and restores nested context after use.
- Web requests roll back writes when a view returns an error status.

## Database roles

The application now connects to manufacturer_erp1 as zentro_manufacturer_app,
not postgres. The runtime role is not a superuser, table owner, role creator or
database creator and has no RLS bypass privilege. Grants cover only the enabled
platform tables; SELECT permission on all legacy ERP test tables is absent.

Private local credentials are stored in Git-ignored .env. Maintenance credentials
are isolated in Git-ignored .env.maintenance and loaded only by explicitly selected
manufacturer_erp.maintenance_settings. Never run the web server with maintenance
settings, because the maintenance account bypasses RLS.

## Commands

Normal application:

    python manage.py runserver

Tests and schema migrations require the maintenance account:

    python manage.py test core --settings=manufacturer_erp.maintenance_settings
    python manage.py migrate --settings=manufacturer_erp.maintenance_settings

Runtime grants are explicit. Future tables/sequences need reviewed grants before
being exposed through the runtime application. Do not grant broad access to all
legacy tables or grant CREATEDB to the web application's role.

## Verification

37 tests passed against PostgreSQL. Nine new tests use a non-owner, non-bypass
role to check raw ORM queries, missing/forged context, platform superuser boundaries,
cross-manufacturer insert/update, employee writes, inactive memberships, event
ownership/actor validation, event immutability and API tenant-context propagation.

Creation and stage advancement were also verified through the APIs with the actual
runtime role. Temporary validation records were rolled back. Real user accounts,
memberships and legacy test records were not changed.

Backup before the schema change: platform/backups/before_rls_20261023_032828/.

## Scope and next development

This secures the currently enabled order-tracking business tables. Manufacturer,
membership and workflow configuration remains guarded by API permissions. The
legacy ERP business modules remain disabled and need their own tenant ownership,
RLS policies, constraints and transaction services before activation.

Next: real enquiry, quotation and sales-order documents and custom screens, using
the same tenant context, backend/frontend separation, pagination and Select2 rules.
This milestone does not complete the remaining ERP, OTP or subscription features.
