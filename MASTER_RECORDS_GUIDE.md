# Items, customers and suppliers

Restart the development server, refresh the browser and sign in with a manufacturer account. Open **Items, customers & suppliers** from the workspace sidebar. The page uses your manufacturer's branding. Platform administration does not grant access to manufacturer business records.

Manufacturer admins create/edit/deactivate/reactivate records; employees can view records and change history. No new login credentials were created in the real database.

## Item setup

Choose a permanent unique code and a descriptive name. Select the item type (raw material, purchased component, made component, subassembly, finished product or service), base stock unit, supply route and tracking mode. Enter technical specifications, HSN/SAC, default tax, reorder level and expected procurement lead time where applicable.

The code, type, base unit and tracking mode cannot be changed after creation. These identify future inventory movements. Create a new item if that identity changes. Services use Buy without stock tracking. Serial tracking requires NOS. Raw and purchased items use Buy; use Made component for an in-house component. Unit conversion and custom units are not yet implemented.

Tax is a configurable default, not a determination of statutory tax treatment. HSN/SAC and GSTIN checks validate format, not government registration.

## Customer and supplier setup

Choose Customer, Vendor or Both. Enter a permanent unique code, display name, contact email or phone, and registered/billing address. Legal name, GSTIN, shipping address, payment terms, credit days and notes can also be maintained. Credit days range from 0–365.

These records provide reusable master data. Existing commercial documents retain independent historical snapshots; automatic selection into those documents is a subsequent integration step.

## Changes and review

Save changes before switching screens. The page warns about unsaved changes. If another user edits a record, reload before saving again. Inactive records remain available through the Status filter; provide a reason to deactivate or reactivate. Codes remain reserved while inactive. Records are retained to protect references and history.

Search by code/name and filter by category/status. Registers support 10, 25 or 50 rows per page. The change history is paginated separately and records the actor, action, timestamp, reason and backend snapshot.

## Verification and current boundary

71 automated PostgreSQL tests passed across core, commercial and manufacturing masters. The new app has enforced tenant RLS; audit events have no update/delete policies. A smoke check using the actual restricted application role passed and its temporary writes were rolled back. Item and customer forms were verified in an isolated browser preview.

Purchasing, inspected receipts/returns, inventory balances and a quantity movement ledger are now available in Purchasing & inventory; see PURCHASING_INVENTORY_GUIDE.md. Production and accounting remain pending. Master records identify items and parties; they must never be edited to simulate stock movements.
