# Production workflow

Open Production from the manufacturer workspace. Manufacturer administrators record production; employees currently have read access. The workspace uses manufacturer branding, paginated tables and searchable Select2 controls.

## Plan and release

1. Release an engineering BOM. Choose **Plan production job** from engineering, or select its released BOM in Production.
2. Enter quantity, planned dates, finished-stock location and instructions. Standard stock jobs require a replenishment justification. Sales-order jobs cannot exceed the remaining order quantity.
3. Save the draft. Review scaled materials, scrap allowances, operation sequence, operator assignments and the operation at which each material enters production.
4. Submit, approve and release. Released definitions are frozen. Made components may have child jobs against their retained child BOM; their accepted stock must subsequently be issued to the parent job.

## Execute and reconcile

1. Reserve available stock by location and lot, then issue the reservation. Issue reduces warehouse stock and records work in progress.
2. Start the job. Record consumption or scrap against the actual issue. Return unused material against its original issue. Consumption does not reduce warehouse stock a second time.
3. Record each operation's processed and good quantities, time, operator and notes. Later operations cannot exceed good output from the preceding operation. Scrap requires an explanation.
4. Report output after the final operation. Inspect every batch and divide it into accepted, scrap and rework quantities. Only posting accepted output adds finished stock.
5. Record rework operations and a linked output inspection for rework batches. Do not issue the base BOM again automatically.
6. Complete only after reservations, issued material, operation quantities, quality decisions and rework reconcile. Short completion requires a detailed reason and records the unproduced remainder separately from scrap. Close the completed job to archive it.

Over-plan material use requires explicit administrator variance authorization and a detailed reason. Serial/count units require whole quantities. Requests use version checks and retry identifiers; repeated posting cannot duplicate stock movements. Protected attachments and immutable history support review.

## Testing boundary

Automated PostgreSQL tests cover normal production, reservations, concurrent allocation, WIP returns, consumption, stage-specific scrap, rework, short completion, child jobs, order capacity, serial output, permissions, tenant isolation and repeated requests. An actual restricted-role transaction exercised engineering release through accepted finished stock and was rolled back.

The isolated desktop browser flow passed from job creation through submit/approve/release, reserve/issue/start/consume, operation reporting, output inspection/posting, completion and closure. Verified raw stock 20 → 16 KG and finished stock 0 → 2 NOS, with exactly one issue and one finished receipt in the ledger. Evidence: production-finished-preview.png and production-ledger-preview.png. Native printing, mobile layouts, production load and department-specific operator write permissions are not signed off. Financial WIP valuation, packaging, dispatch and delivery are separate remaining milestones. This guide is not a full-application production-readiness declaration.

