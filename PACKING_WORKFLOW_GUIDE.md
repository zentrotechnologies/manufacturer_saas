# Packing customer goods

Sign in to the manufacturer's workspace and choose **Packing & fulfilment**. Manufacturer administrators plan and approve packages; employees currently have read access. Use one record per physical crate, carton, pallet, bundle or loose packed product, belonging to one customer order.

## Prerequisites

- A confirmed sales order with its delivery address checked.
- Released order engineering that identifies the finished item and uses the same unit as the sales-order line.
- Posted, quality-accepted production output and sufficient available finished stock. Root production for this order line, or standard stock production matching its released item, can be selected. Child-job components are not directly packable as finished customer goods.

## Plan, inspect and hold

1. Choose **Plan package**, then search for the confirmed sales order.
2. Enter package type, shipping marks, seal number, measured net/gross weights in KG and outside dimensions in CM. Gross weight must cover the product and packaging.
3. Add contents: select the customer order line, accepted production output and its current stock location. Enter the quantity. Each contents row retains its production job, output report, item, store and lot/serial identity.
4. Add lifting, orientation, protection and storage instructions and packing notes. Save the plan.
5. Submit for packing review. Confirm the actual contents, protection, customer/package labels and measured weights/dimensions. Enter the inspection reference or detailed review reason.
6. **Confirm packing & hold stock** reserves those finished goods for this package. On-hand stock stays unchanged; available stock decreases. The record becomes read-only and keeps its review history. Repeat approval does not create another hold.
7. Add supporting photographs or inspection documents. Private PDF/PNG/JPEG evidence uses the shared validation limits: 10 MB each, at most 20 files. The packing list includes manufacturer identity, order/customer, marks/seal, contents, production trace, quantities, dimensions and handling instructions.

The application limits the aggregate quantity assigned to other active packing plans against both the sales-order line and the accepted production batch. Draft plans commit these quantities but do not hold physical stock. Rejected/cancelled plans free their commitments; reopening rechecks availability. Count and serial units must be whole, with one serial per quantity-one line. Unit conversion is not inferred.

## Corrections

Submitted plans may be withdrawn or rejected with a reason. A packed package must be physically unpacked using **Unpack & release stock** before editing. This releases the hold and returns it to draft. It does not add stock or duplicate production output. Then correct, save, resubmit and inspect again. Cancellation is available for unused draft/submitted/rejected plans, and retains the audit history.

## Verified evidence and remaining work

- Thirteen packing tests pass on PostgreSQL, covering normal holds/unpacking, quantity commitments, rejected-plan reopening, physical checks, stale updates, frozen records, role/tenant access, measurements, source matching, hold protection, creation replay, pagination and database policies.
- The full implemented suite passes 126 tests. Subsequent human-readable audit wording passed the focused 13 tests. Script checks passed and no pending model/database migrations were detected.
- Actual restricted-role create → submit → approve/hold → unpack smoke passed with every temporary sale, stock and packing record rolled back.
- Isolated desktop browser create → content selection → save → submit → confirm/hold → unpack passed. Four coolers remained on hand: packing held two and left two available; unpacking restored four available. Screenshots: packing-package-preview.png, packing-contents-preview.png and packing-held-stock-preview.png. Temporary database/media and a separate QA cookie protected real data.
- Database backup: platform/backups/before_packing_20261023_143429/database.dump. Additive fulfilment migrations 0001/0002 are applied; five tables have forced PostgreSQL tenant isolation and composite references. Real packing/production/stock counts were verified zero after rollback checks.

Controlled shipment creation, dispatch movements, transit updates, delivery acknowledgement and customer returns are the next work. Do not dispatch goods through an unrelated stock adjustment. Carrier integrations, statutory invoice/transport documents, native print acceptance, full mobile/accessibility/dark-mode testing and department-specific operator permissions are not signed off. The entire application remains incomplete and is not production-ready.
