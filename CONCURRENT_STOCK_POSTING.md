# Concurrent stock-posting acceptance

ManufacturingSupply.test_concurrency runs four real two-connection PostgreSQL races through the actual stock document action API. Each worker authenticates using a different user's JWT and SET LOCAL ROLE zentro_manufacturer_app. The test checks both connections are distinct and the effective role is neither superuser nor BYPASSRLS. A barrier starts the competing attempts together; bounded lock/statement/barrier timeouts prevent a silent hanging test.

Verified cases:

1. Two approved6-unit receipts compete for one10-unit purchase order. One posts; the other is rejected400. Stock is6, the PO has4 remaining, one receipt stays approved and exactly one receipt movement/post event exists.
2. Two admins post the same approved10-unit receipt using the same version. One posts200; the other receives409. Stock is10 with one movement/event. Reposting the current saved version succeeds without another movement or version change.
3. Two approved8-unit stock decreases compete against10 on hand. Only one posts; the second is rejected400. Stock remains2 with no negative quantity or extra movement/event.
4. A valid manufacturer's admin and a foreign manufacturer's admin concurrently target the same receipt. The valid attempt posts200; the foreign attempt receives404. No foreign stock or foreign actor event is created.

Setup uses only a disposable Django test database whose name starts test_. It reproduces inspected privilege metadata from core/runtime_test_grants.json in that database. It does not modify working-database grants or create/replace the cluster runtime role. Purchase orders, receipts and adjustments are prepared through existing APIs; the two workers share no database connection or token. The existing stock services/validators/locking were retained; no production fix was needed for these cases.

Run from platform:

```powershell
python manage.py test ManufacturingSupply.test_concurrency --settings=manufacturer_erp.maintenance_settings --noinput
```

Evidence: initial three tests passed4.562s; all four passed5.918s. Final full-suite and recovery results are in DEVELOPMENT_PROGRESS.md. Tests exercise committed independent transactions in the disposable database, rather than mocked locks or service return values.

This is targeted concurrency acceptance, not a load benchmark or proof of every interleaving. It does not cover all simultaneous cross-module operations, real operator latency, deadlocks under arbitrary workloads, a fresh Ubuntu role installation, or each manufacturer's actual acceptance policy. Existing sequential tests separately cover partial receipts/rejections/returns and other document validations. Working users, permissions, business data, original ERP and media remain unchanged.

Final evidence26 October2026: full382 PostgreSQL tests passed114.107s; matched recovery verified at platform/backups/restore_rehearsal_20261026_013417/verification.json with122 tables/864 rows/82 forced-RLS/two media, no pending migrations and scratch removal.
