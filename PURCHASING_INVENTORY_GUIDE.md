# Purchasing, inspection and stock control

Restart the development server and hard-refresh your browser. Sign in as a manufacturer admin and open **Purchasing & inventory**. Employees currently have read-only access. Platform superadmin configuration access does not grant manufacturer business access.

The screens are custom HTML/CSS/JavaScript with AJAX, manufacturer branding, Select2 searching and paginated registers, lines, attachments and history. Stock is changed through posted documents, not by editing a balance or clicking the order tracker.

## Prepare master records and locations

Create items and suppliers in Items & suppliers. Purchased materials/components use Buy or Mixed supply. Made components use their manufacturing BOM instead of a purchase order. Services can be purchased and accepted but do not create physical stock.

In Stock locations, add permanent codes and names for stores/receiving areas. Location codes cannot change. Deactivation requires a reason and zero owned stock. Stock quantities use each item's permanent base unit; no numerical unit conversion is performed.

Tracking modes:

- None: leave lot/serial blank.
- Lot: enter the lot/batch identifier on receipt, transfer and adjustment.
- Serial: enter one line per serial, quantity 1. Receipt drafts provide Split serial units for a multi-unit delivery. The same serial cannot be in two locations or appear twice in one stock document.

## Purchase request

Start a request from a released order BOM using **Create material purchase request** on its engineering page, or create a request from Purchasing & inventory and select a released BOM. Saving first populates nested Buy requirements, including planned scrap. Review stock already available and reduce requested quantities before submission. The system does not automatically allocate stock or subtract all available stock from demand.

For replenishment/ad-hoc demand, add items manually and document the reason. Enter the material need-by date. Submit and approve the request; neither action buys or moves stock.

Only one uncancelled request is generated per engineering package. A replacement engineering revision cannot generate a new request while earlier-revision demand remains active. Reconcile its POs, then close/cancel the old demand before generating the replacement. Existing stock and supplier commitments require review; automatic engineering-change delta procurement is not implemented.

## Vendor purchase order

From an approved request, choose Create vendor PO. Select the supplier, enter expected delivery, currency, positive prices, tax rates, payment and delivery terms. Remove/reduce lines to split demand across suppliers. Committed draft/submitted/approved/issued PO quantities count against the approved request, preventing duplicate purchasing against the same demand.

An ad-hoc PO without a request requires a written requirement justification. Submit, approve, then Record PO issued with the external supplier communication/reference. This records an action performed outside the application; it does not send an email. PO approval/issue does not increase inventory.

If a supplier cannot deliver the remainder, resolve pending receipt drafts and Close remaining PO balance with a reason. Its unfulfilled portion becomes available for another PO against the open request. An approved purchase request can be closed only after open downstream POs are resolved. Closing a request ends further purchasing against it; create a reconciled replacement requirement if necessary.

## Goods receipt and inspection

From an issued PO, choose Record inspected receipt. Enter the actual delivery date, supplier delivery-note/receipt reference, optional invoice reference and receiving location. Enter delivered and accepted quantities per line; rejected quantity is calculated as delivered minus accepted. Rejections require inspection notes. Pricing/tax comes from the PO.

Partial deliveries are allowed. Accepted quantities cannot exceed the PO's outstanding accepted balance. Rejected quantities do not satisfy the order, so replacement deliveries may subsequently be received. For serialized items, accept or reject each whole unit and record its serial.

Save, submit, approve, then Post stock / inspection with an inspection reference. Only posting increments accepted owned stock. Rejected vendor-owned goods remain recorded on the receipt and available for a rejected-goods return; they do not appear as usable owned stock. A separate quarantine/inspection-location movement system for vendor-owned goods is not implemented.

Fully accepted orders close automatically. The corresponding request closes when all requested quantities are accepted. Service acceptance follows the same review/posting controls without inventory movements.

## Vendor returns

From a posted receipt, choose Create vendor return. Select the source receipt line, quantity and Accepted stock or Rejected goods bucket. Enter the return location, return challan/vendor reference and a reason for each line. Lot/serial identity comes from the original receipt.

After review/approval, posting an accepted-stock return decreases available owned stock. Posting a rejected-goods return records the physical return without reducing owned inventory again. Returned quantities cannot exceed the remaining source bucket. If accepted stock has been consumed/reserved or moved away, use an available location with the same identity; the system will reject insufficient stock.

Accepted returns can reopen an automatically completed PO for replacement. Manually closed PO/request demand stays closed. These are stock/return documents, not statutory supplier credit notes or general-ledger accounting entries.

## Opening stock, corrections and transfers

Create a Stock adjustment, select Increase or Decrease, choose the location, enter base-unit quantities/lot/serial and document the reason. Submit, approve and post. Use this controlled path for opening stock or justified corrections; balances have no direct editing endpoint.

For a Location transfer, choose different source and destination locations and record the quantity/identity. Both sides post in the same transaction. Insufficient unreserved stock or any later-line error rolls back the entire document and all movements. Negative stock is not permitted.

Posted documents cannot be edited/cancelled. Use a controlled subsequent adjustment/return to correct stock, preserving the original history. Request/PO source lines with retained downstream references cannot be rewritten; cancel an unused chain and create a replacement instead.

## Registers, evidence and reporting

Stock balances show item, unit, location, lot/serial, owned quantity, reserved quantity and available quantity. Reserved fields are a foundation only; production/order reservation workflows are not yet implemented. The movement ledger records signed quantity, resulting balance, source document, actor, timestamp and reason. Receipt +8 and accepted return −2 therefore leave 6 in stock.

Search registers and choose 10/25/50 rows. Documents support up to 1,000 lines with 10-line page controls. Upload supplier quotation/delivery/invoice/inspection/return copies as protected PDF/PNG/JPEG files up to 10 MB each, maximum 20 per document. Manufacturer-branded Print / Save PDF is available; native print output was not visually verified.

The order tracker moves to Procurement when approved BOM demand begins, and to Goods receipt when accepted physical goods are posted, after all order lines have released engineering. The receiving stage indicates receiving activity, not full material availability/reservation for production. Returns do not move the tracker backwards; actual stock checks remain authoritative.

## Evidence and remaining limits

97 PostgreSQL tests passed across core, commercial, masters, engineering and supply. They include partial/rejected receipts and replacement, source quantity commitments, returns, service acceptance, serial/lot rules, transfer/negative-stock checks, all-or-nothing rollback, idempotent creation/posting, stale versions, tenant isolation, guarded balances, append-only ledger, engineering-demand reconciliation and tracker handoffs.

Actual restricted-role PO → issue → receipt → posting → stock lookup passed with all temporary records rolled back. Isolated browser testing completed request → supplier PO → receipt of 10 kg / acceptance of 8 kg / rejection of 2 kg → accepted-stock return of 2 kg; stock and ledger showed 6 kg. No demo supply documents, balances or movements remain in the real database.

Before migration backup: `platform/backups/before_supply_20261023_110345/database.dump`. ManufacturingSupply migrations 0001/0002 are applied with forced RLS on all eight tables, composite tenant references, immutable approved/posted content and restricted runtime grants. Existing users and legacy ERP data were preserved.

Still pending: production reservations/issues/returns, made-component production, WIP and finished output, packing/dispatch/delivery, financial inventory valuation/costing, accounts payable/payment/tax-credit workflows, department-specific permissions, full concurrency/load/mobile/printing acceptance and remaining platform modules. This milestone is ready for focused testing; it does not establish full production readiness.
