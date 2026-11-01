# Shipments, delivery and exceptions

Open **Shipments & delivery** from the manufacturer workspace. Manufacturer administrators record changes; employees currently have read access. Packages must already be confirmed as packed against the same confirmed sales order. One shipment may carry several packages for that order; split dispatches use separate shipments.

## Plan and dispatch

1. Choose **Plan shipment**, select the confirmed customer order, then select the sealed packages travelling together. A package can belong to only one shipment. Its finished-stock hold remains in place while the transport plan is reviewed.
2. Enter planned dispatch and expected delivery dates, carrier/collecting party, transport mode, vehicle/driver where applicable, consignment/collection reference and transport/delivery document reference.
3. Confirm the actual receiving contact, phone and destination. A different destination from the confirmed order requires a detailed explanation. Add route, lifting, protection and receiving instructions.
4. Save, submit and approve the plan. Submitted/approved details are frozen; withdraw to draft to correct them. Cancellation before dispatch frees the package assignments and leaves the goods packed and held for another shipment. Remove packages from a draft shipment before unpacking them.
5. At physical handover choose **Confirm handover & dispatch**. Confirm package quantities/marks/seals, document checks and carrier/vehicle/representative checks. Required references and road vehicle/driver details must be present.
6. Dispatch releases each package hold and posts its negative finished-stock movement atomically. Packages become dispatched and cannot be unpacked or cancelled. Repeating dispatch does not post stock twice. The stock ledger displays the shipment reference and links back to its record.

The shipment manifest includes manufacturer identity, receiver/address, carrier/vehicle, references, packages/seals, item/production trace, lot/serial identities, quantities and handling instructions. It is an operational manifest. Invoice generation, statutory transport-document generation and carrier integrations are separate remaining work; the application currently records the supplied references and evidence.

## Transit and customer receipt

1. Record actual transit, out-for-delivery, delay or failed-attempt updates with occurrence time, location, carrier reference and details. Delays/failed attempts remain visible as exceptions. Updates cannot precede dispatch or the latest transit update, or use an unsupported future time.
2. Upload **Delivery evidence**, then choose **Record delivery**. Enter actual receipt/attempt time, acknowledging person, contact, acknowledgement/POD reference and notes.
3. Enter accepted, damaged and refused quantities for the affected package contents. Leave unreceived quantities outstanding for later delivery. Each acknowledgement supports up to 100 contents lines with paginated entry; their total cannot exceed the goods still in transit. Damage/refusal requires line-level details. Count/serial quantities remain whole.
4. Only full customer acceptance produces the delivered state. Partial acceptance keeps the remainder open. Damaged/refused quantities remain exceptions requiring physical return inspection; they are not automatically counted as received stock. Every delivery needs matching protected evidence attached to this shipment.

Evidence types are transport document, delivery evidence, damage evidence, return inspection and carrier claim. Private PDF/PNG/JPEG files use content validation, 10 MB each and at most 40 per shipment. Evidence and histories are retained; they are not publicly served from the media directory.

## Refused/damaged returns and transit losses

For goods physically returned from an unresolved delivery exception, upload **Return inspection** evidence and choose **Inspect returned goods**. Select the original damaged/refused delivery line, actual factory receipt time, accepted-to-stock and scrap quantities, location for accepted goods and detailed inspection results. The cumulative return cannot exceed that source exception.

Only inspected accepted goods add available stock. Returned scrap does not add stock or decrement warehouse stock a second time. Both reopen the original order's replacement demand; only good returns reopen reusable capacity in the accepted production batch. Repack those good goods against the remaining order quantity. For order-specific production, evidenced lost output and returned scrap also reopen manufacturing capacity; good returns do not authorize duplicate manufacturing. Standard-stock replenishment remains separately justified.

For confirmed goods lost in transit, upload **Carrier claim** evidence, enter the affected contents/quantity, claim reference and detailed investigation reason, and explicitly confirm the loss. It cannot exceed goods still in transit. Dispatch already removed those goods from factory stock, so the loss records their disposition and replacement demand without another warehouse decrement.

Close only after every shipped quantity is accepted, inspected after return, or covered by an evidenced transit loss, with no outstanding transit/return quantity. Closing resolved exceptions does not claim the customer accepted the refused/lost goods or that replacement demand is fulfilled. The order tracker reaches delivery only when all order-line quantities are accepted across its shipments.

## Verified evidence

- Full PostgreSQL suite: **143 tests passed** in 31.896 seconds. Seventeen shipping tests cover dispatch, full/partial acceptance, failed attempts, refusals, good/scrap returns, transit loss, source availability, replacement manufacturing capacity, versions, repeat requests, evidence, contact/address validation, roles, tenant isolation, frozen history and database quantity reconciliation.
- Actual restricted application-role smoke passed create/review/dispatch → accept/refuse → inspect/restock → close. Stock moved 4 → 2 → 3; ledger searches/source links were verified. All temporary business records rolled back and evidence used temporary media.
- Isolated desktop browser passed detailed shipment creation, package/carrier selections, submit/approve/handover, transit update, synthetic proof upload, full delivery and closure. A second shipment passed acceptance of one/refusal of one, blocked closure, source lookup, returned-goods inspection and closure. Across both shipments stock moved 4 → 2 → 0 → 1, with zero final holds. Synthetic evidence fixtures were used only in the temporary preview.
- Screenshots: shipment-delivered-preview.png, shipment-ledger-preview.png, shipment-return-preview.png and shipment-return-ledger-preview.png.
- Backup: platform/backups/before_shipping_20261024_123354/database.dump, 549225 bytes. Additive fulfilment migrations 0003/0004 are applied. All thirteen fulfilment tables use forced tenant RLS and tenant composite references. Reviewed shipments, dispatched packages and logistics facts are protected; deferred reconciliation verifies delivery/loss limits, return stock movements and reopened quantities.
- Real packing, shipping, production and stock business records were verified zero after rollback checks. No pending model/database migrations; changed scripts passed syntax checks.

## Remaining acceptance and application scope

Native print output, full mobile/accessibility/dark-mode acceptance, broader load/concurrency tests, independent carrier evidence verification and complete two-manufacturer pilot walkthroughs remain pending. Admin-only recording is still in place; department/operator permissions and reporting-manager approval separation are not complete.

Post-acceptance warranty/RMA returns, credit notes/refunds, receivable/payable accounting, tax/invoice generation, financial inventory/WIP valuation, replacement procurement automation and carrier integrations are not delivered by this milestone. The wider authentication/OTP, employee, subscription, notification/background-job and deployment work remains in scope. The full application is still incomplete and is not production-ready.
