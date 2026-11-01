# Manufacturer operational overview

Sign in with a manufacturer membership and open Overview. Operational records shows enquiries/sales, drawings/BOM, purchasing/stock documents, production jobs, packages and shipments. Open module takes you to its full searchable, paginated register.

Each card counts current saved records, grouped by kind and status, including drafts and closed records. Revisions stored as separate documents count separately; these are not unique customer demand, throughput, stock quantity, stock valuation or completion percentages. Empty modules say No records yet. Refresh the page or return to Overview to reload counts. Multi-module reads use the normal database transaction isolation; concurrent changes may be visible between aggregate queries rather than one synchronized reporting snapshot.

GET /api/Reports/<tenant>/overview/ requires an active authorized manufacturer membership and available manufacturer access. Employees can read the same operational scope as existing manufacturing registers; a platform superuser without membership cannot read it. Unknown filters are rejected and business responses are private/no-store. No accounting values or employee personal records are returned.

Verified:349 tests across implemented apps, including five overview tests and restricted PostgreSQL role coverage. Browser verification used synthetic SQLite data, isolated media/cookies and disabled external email. Actual working database, users and original ERP were untouched. Mobile/load and production deployment acceptance remain outstanding.
