# Engineering drawings and released BOMs

Restart the development server, refresh the browser, sign in as a manufacturer admin and open **Engineering & BOM**. The page uses the manufacturer's logo, colour and identity. Employees have read-only access; platform configuration access does not grant business-data access.

## Start from a confirmed order

First create the required item masters: the output must be a made component, subassembly or finished product with Make/Mixed supply. BOM components may be purchased or made stock items; services are excluded from the physical BOM. Create and confirm the commercial sales order before starting order engineering.

Select **New engineering package**, choose Order engineering, select the output item and confirmed sales-order line, then enter title, variant, technical criteria and output quantity per BOM batch. The output unit must match the order unit. SQM/M2 and LITRE/L are accepted aliases; no numerical unit conversion is performed.

Add components with base-unit quantities, scrap allowance, Buy/Make route, operation and notes. Make components require a released standard BOM for the same component. Circular structures, inactive items, inconsistent routes, excessive nesting and oversized material requirements are rejected. A BOM supports up to 100 component lines and a nested plan up to 1,000 entries / 10 levels.

## Drawings and approval

1. Save the draft. Upload GA/technical drawings with drawing number, revision and title. Supported content is PDF, PNG or JPEG up to 10 MB each; up to 40 retained files per package.
2. If a new drawing is unnecessary, explicitly select No and document a waiver/existing approved design reference. This is an admin decision, not an automatic manufacturer-specific bypass.
3. Submit for review. The package becomes read-only. Internal approval validates the component graph and drawing requirement again.
4. If customer technical approval is required, upload the matching approval evidence after internal approval, then record the customer's approval reference. This records an externally obtained approval; it does not email the customer or provide an electronic signature portal.
5. Release the BOM with release notes/reference. The released package is controlled and cannot be edited or returned to draft. Database protections also freeze its contents and component rows.

Internal approval and release currently use the Manufacturer Admin role. Separation of preparer/reviewer roles and employee-specific engineering permissions are not yet implemented. Customer approval requirements can be explicitly configured for each order package; standard BOMs use internal approval.

## Standard BOMs and revisions

Choose Reusable standard BOM for item/variant designs independent of orders. A released standard can be selected when creating an order package. The component list, drawings, batch quantity and technical specification are copied into a new draft, which follows its own order approval requirements.

Create a revision from a released or rejected package when engineering changes are necessary. The previous released revision remains valid while the replacement is drafted and approved. Releasing its replacement supersedes it. Customer approval evidence does not carry approval forward into a new revision. Existing downstream transactions retain the exact released package they used. Purchasing is now available: reconcile/close older-revision purchase demand before generating a replacement request. Production remains pending.

Withdrawal for correction invalidates current customer approval evidence. Incorrect files can be withdrawn within draft packages with a reason; they are retained for history and download. Number/revision identities cannot be reused within the same package. Create a new package revision if the retained-file limit is reached.

## Planning, tracker and documents

The material plan expands quantities for the full ordered output (or one standard BOM batch), including scrap and quantity rounding. It does not reserve, purchase, receive or consume stock. Serial-tracked components round planning demand to whole units; other components use three decimals.

The tracker moves into design/specification when order engineering begins. It moves to Bill of materials after every order line has a released engineering package, using the matching stage in the order's saved route. It does not move backwards when an engineering revision is prepared.

Package registers, component tables, file tables, material plans and history are paginated; selects use Select2, including server-side searching for items/orders/BOMs. Use Print BOM / Save PDF for a manufacturer-branded document. Unreleased documents print an uncontrolled watermark. Native print-dialog output was not visually verified.

## Verification

82 automated PostgreSQL tests passed across core, commercial, masters and engineering. Engineering tests cover approval/release, revisions, drawing evidence, protected downloads, nested quantities, circularity, inactive/cross-tenant references, wrong units, stale edits, tracker gating, invalid files and raw SQL protections. An actual restricted-role create → submit → approve → release → plan smoke passed with all writes rolled back.

Browser verification completed an order-linked package with a 25 kg component and 5% scrap: two ordered units produced a 52.5 kg material plan. Demo drawing/evidence uploads, internal/customer approval and release passed. These were isolated test records, not real manufacturing documents. See engineering-release-preview.png.

Backup before migration: `platform/backups/before_engineering_20261023_100517/database.dump`. Additive ManufacturingEngineering migrations 0001/0002 are applied. Existing users and legacy ERP tables were not replaced.
