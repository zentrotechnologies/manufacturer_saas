# Enquiry → quotation → confirmed sales order

Implemented 23 October 2026 in the existing working-copy architecture:
backend/Commercial for models, serializers, services, class-based APIs and URL
routes; frontend/Frontend_Commercial for page views/routes; templates/Commercial
and static/platform for custom HTML/CSS/JavaScript/AJAX screens.

## Open and test

Restart the development server, hard-refresh, and log in with a Manufacturer Admin
account. Choose **Enquiries & sales** in the workspace sidebar or open /commercial/.
The Zentro platform account does not gain access to manufacturer business records.
Employees have read-only access to their own manufacturer's documents under the
current two-role permission model. More granular commercial roles remain future work.

### 1. Enquiry

Choose New enquiry. Enter customer/company, requirement/project title, contact
person, email/phone, GSTIN if applicable, billing/delivery addresses, document date
and enquiry channel. Add item descriptions, technical specifications, HSN, units
and positive quantities. Estimated prices can be zero at enquiry stage.

Save draft to obtain a company/year-specific ENQ number. Supporting documents can
then be uploaded. Submit for review requires a customer email or phone, valid dates
and line items. Submitted records are read-only. Qualify the enquiry to permit
quotation conversion, or reject with a reason. A rejected enquiry can be reopened
with a reason. Qualified enquiries retain links to their quotations.

### 2. Quotation

Create quotation from a qualified enquiry. Customer details, requirements, items
and terms are copied into an independent quotation draft with a QUO number.
Enter positive prices, quotation validity, billing address, payment terms, delivery
terms and warranty/special conditions as appropriate. Discounts and tax percentages
are validated per line. Freight/other charge is treated as a separate tax-inclusive
amount; the module does not calculate additional GST on that charge automatically.

Save → Submit for review → Approve → Record quotation issued → Record customer
acceptance or decline. Issuance records that the quotation was shared externally;
it does not send an email. Acceptance requires an external customer reference and
cannot be recorded after expiry. Actual customer communication remains external.

Issued/rejected quotations may be revised; accepted quotations may be revised
only after resolving any active downstream orders. Revision preserves the original
as superseded and creates a new draft linked to the previous revision. The new
version requires review, issuance and fresh customer acceptance. Attachments on
earlier versions remain accessible through those documents; they are not silently
copied or represented as newly uploaded evidence.

### 3. Sales order and confirmation

Create sales order from an accepted quotation. Enter the customer PO/reference,
PO date, promised delivery date and delivery address. Submit for review → Approve
→ Confirm sales order. Prices, quantities, item descriptions and currency must
match the accepted quotation; commercial changes need a reviewed quotation revision.
PO dates cannot be future-dated at confirmation and promised delivery cannot be past.

Confirmation creates a linked manufacturing tracker at Sales order confirmation.
It cannot be confirmed twice. Its generic manual Next stage action is blocked:
engineering, drawing/BOM approval and production documents must be implemented and
completed before the next stages can progress. Those later stages are not simulated.

### Corrections and cancellation

Submitted/approved documents can be returned to draft with a correction reason;
approval must then be obtained again. Issued quotations use revisions instead.
Cancellation requires a reason and is blocked while active downstream documents
exist. Confirmed orders cannot be cancelled through this initial commercial module;
controlled downstream amendment/reversal workflows remain to be built.

## Forms, lists, attachments and printing

- Search by reference/customer/requirement; filter by type and status.
- Every data table has pagination: the register supports 10/25/50 rows and the
  line editor pages through 10 rows while retaining all items. Limit: 100 items/document.
- Every select uses the locally bundled Select2 library.
- Customer information is captured as document snapshots. Reusable customer/item masters and explicit draft prefilling are now available; see COMMERCIAL_MASTER_COPY_GUIDE.md. Permanent master links and a customer self-service portal remain unimplemented.
- Amounts are computed server-side with Decimal and explicit per-line rounding.
  Saved/read-only screens use persisted server totals. Unsaved previews are indicative.
- Supporting PDFs/PNGs/JPEGs are limited to 10 MB and 20 attachments per document.
  Actual file contents are checked, images normalized, and downloads require tenant
  authentication. Evidence can be appended after issuance/confirmation without
  changing the locked commercial contents. Cancelled/superseded records reject uploads.
- Print / Save PDF produces a company-branded print layout for the browser's
  print/PDF dialog. Draft/unissued documents are clearly marked.
- History records actors, statuses, reasons and document snapshots. Optimistic
  versions prevent a stale form from overwriting newer changes. Uploads are audited.

## Database and security verification

Applied Commercial migrations 0001–0003 after PostgreSQL backups at:

- platform/backups/before_commercial_20261023_035542/
- platform/backups/commercial_validation_20261023_040453/

New tables use forced PostgreSQL RLS with active membership checks. Composite
foreign keys prevent cross-manufacturer source/revision/item/event/attachment links.
Financial bounds, valid statuses/types and total reconciliation have database checks.
Runtime grants are explicit; history has insert/read access only. Legacy ERP test
tables and existing user accounts were not changed.

64 PostgreSQL tests pass, including lifecycle, financial validation, revisions,
expiry, stale writes, role access, protected evidence and raw database isolation.
The complete lifecycle was verified in a browser using isolated test data and
through the actual restricted runtime role inside a rolled-back transaction.

Run tests with:

    python manage.py test core Commercial --settings=manufacturer_erp.maintenance_settings

This is the commercial-document milestone, not the entire Manufacturing SaaS.
Next: engineering/GA drawings and BOM release, then procurement/inventory/production
and dispatch/delivery. Automated email delivery, detailed delegated approval roles,
accounting invoices, OTP/recovery and subscriptions remain separate milestones.
