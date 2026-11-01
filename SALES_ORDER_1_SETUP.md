# Barge Cranes — SO/2026/00001 support setup

Created 27 October 2026 at the user's request. This is an illustrative software-test setup, not an engineered crane design.

| Record | Code/reference | Unit / quantity | Status |
|---|---|---|---|
| Manufactured output | SO1-GIRDER-NOS | NOS | Active master; engineering pending |
| Provisional steel plate | SO1-PLATE-PROVISIONAL | KG | Grade/thickness pending |
| Provisional stiffener steel | SO1-STIFFENER-PROVISIONAL | KG | Section/grade pending |
| Provisional welding consumable | SO1-WELD-PROVISIONAL | KG | Specification pending |
| Order engineering/BOM | ENG/2026/00001 | 1 NOS output | Draft, linked to confirmed sales-order line53 |

The sample BOM contains plate2000 KG, stiffener steel300 KG and welding consumables20 KG. These are explicitly illustrative quantities, not a calculated takeoff. Zero scrap and zero default tax are unset planning defaults and require verification. Do not procure or fabricate from this example.

Original GIRDER-24M (TON) retained unchanged. New NOS output matches the order unit; no automatic TON/NOS conversion. No released standard BOM, approved drawing, customer approval, purchase order, goods receipt, stock adjustment, production job, packaging or delivery was fabricated. No supplier or opening stock was invented.

Pending: engineer-approved load/span/design calculations, dimensions, steel grades/sections, component takeoff, fasteners/coatings and process requirements, actual scrap, traceability and HSN/tax. Confirm rail/busbar/bracket make-or-buy and their specifications/quantities. Erection remains a service; current dedicated service/direct-purchase sales fulfilment routes are incomplete.

Open Drawings & BOM and ENG/2026/00001. Review/edit the draft. Upload genuine drawings, replace all illustrative quantities and provisional identities with approved ones, then obtain internal/customer approval and release. Released standard BOM is optional for this order and remains blank.

Verification: actual restricted PostgreSQL role can read the scoped package; output and order units match; three components and creation audit exist; missing drawing blocks submission. No stock/purchasing/production postings made.

Database backup: maintenance_snapshots/before_order_setup_20261027_010117/database.dump, checksum and readable catalog verified. No full recovery rehearsal performed for this snapshot.
