# Manufacturing API lineage acceptance

The new core.test_manufacturing_chain test creates one connected document lineage through the actual REST APIs. It uses JWT authentication and, on PostgreSQL, SET LOCAL ROLE zentro_manufacturer_app with explicit assertions that the role is neither superuser nor BYPASSRLS. Test setup contains only licensed tenants, users/memberships, a workflow, raw/finished item masters, a supplier and a warehouse. It does not seed confirmed orders, released BOMs, posted receipts, completed jobs or delivered shipments.

The chain covers enquiry submission/qualification, quotation approval/issue/customer acceptance, confirmed sales order, GA drawing upload, internal review/customer approval evidence and released order BOM. Engineering demand produces a purchase request, supplier purchase order and inspected posted receipt. Production reserves/issues/consumes that stock, records an operation, inspects/posts finished output and completes the job. Packing holds the accepted output, shipment approval/dispatch posts stock once, delivery evidence records physical receipt and the shipment closes. Final shipping report confirms accepted quantity and zero transit quantity.

The fixture uses two finished units and four KG of purchased/consumed material. The assertions prove raw and finished balances both end at zero, packing holds end at zero and only one dispatch movement exists. This is a representative normal order-specific manufacturing path, not proof of every exception or every manufacturer's operating policy. Existing module tests cover revisions, rejections, partial quantities, returns, child jobs and concurrency separately; full manufacturer pilot acceptance remains required.

## Restricted-role test bootstrap

Fresh Django test databases do not inherit all separately provisioned application-role grants. Before evaluating the business chain, the fixture reproduces inspected live privilege metadata from core/runtime_test_grants.json in the disposable test database. SQL object names are quoted and privilege names allowlisted. No grants are applied to the working database by this test. The captured manifest contains231 table-privilege entries, two column-only entries and158 sequence-privilege entries, with no credentials, user identities or business records. It is a dated local test baseline, not a general production provisioning policy.

The early failures identified missing test-database grants and invalid test inputs: engineering must link through a purchase request, the request needs a need-by date, quality inspection rejects unrelated fields, and delivery address changes need justification. Test inputs were corrected to follow these validations; business validators, RLS and permissions were not relaxed.

## Evidence — 25 October 2026

Focused PostgreSQL acceptance test passed in3.062s; session22183 exited0 and test database destruction confirmed. Combined suite then passed254 tests in84.078s (session38765 terminal0, test database destroyed). Added a final original-order tracker assertion and reran the focused chain: passed in3.090s, session27862 terminal0. The tracker reaches Delivery after physical receipt. No working manufacturer data was created or replaced. No business validator or permission change was needed.

Run from platform with the verified environment:

```powershell
.\.venv\Scripts\python.exe manage.py test core.test_manufacturing_chain --settings=manufacturer_erp.maintenance_settings --noinput
```

For restricted-role coverage the PostgreSQL runtime role must already exist on the local cluster. SQLite cannot establish PostgreSQL RLS evidence. Recovery/deployment credentials and role provisioning remain separate operational requirements.
