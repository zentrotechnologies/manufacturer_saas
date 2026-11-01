# Manufacturing SaaS — module-wise remaining work

Reviewed30 October2026 against the active project at C:/Users/mahes/OneDrive/Documents/ChatGPT/Manufacturer Saas/platform.

This is a source/configuration audit, not a fresh complete browser or regression acceptance. Checked current app routing, commercial/HR models and services, navigation, permission rules, operational guides and latest progress. Django system check passed; applied-database migration plan is empty. Working joining cases/payroll policies/payroll runs are0. Quotation email and notification email modes are disabled. No application source or business records changed during this audit.

Labels: BUILD = missing implementation/integration; CONFIGURE = supply real company inputs; VERIFY = implemented but requires acceptance; CONFIRM = scope/business rule decision.

## Highest priority findings

- BUILD: /workforce/ and its HR APIs exist, but the canonical shared menu does not currently contain an Onboarding & payroll entry. Restore a permission-aware menu entry and test manufacturer/employee visibility.
- BUILD: physical manufacturing currently expects engineering release for all sales-order lines. Mixed orders need explicit manufactured, purchased/resale and service routes. Otherwise erection/services and bought-out goods can block tracker/BOM/packing completion. This is directly relevant to the Blue Star order.
- BUILD: customer sales invoicing, receivables and supplier invoice/payable integration are not the platform subscription invoice module and are not delivered as complete ERP workflows.
- CONFIGURE: HR/payroll has no working company setup; actual payroll policies, records and reviewers must be supplied. The existing calculation is manual paid-day attestation, not automatic attendance/statutory payroll.
- CONFIGURE/VERIFY: quotation and employee-notification mail are disabled. SMTP/sender plus actual Redis/Celery/beat operation are unverified.
- VERIFY: latest historical business/role selection402 and later11 HR checks passed27 October. These overlap and are not a fresh30 October full-suite result. Deleted deployment templates still leave obsolete deployment-bundle checks unresolved.

## 1. Zentro platform and manufacturer administration

Existing: manufacturer profiles/branding, tenant workspaces, manufacturer accounts, company-level menu grants, subscription access controls and platform configuration boundary.

- [ ] CONFIGURE: real legal/invoice identities, logos, contact/reply-to addresses and operational settings for each manufacturer.
- [ ] CONFIGURE/VERIFY: complete onboarding checklist for new manufacturers: access period, administrator, module ceiling, roles, numbering, business route, sites, masters and opening balances.
- [ ] VERIFY: onboarding/suspension/reactivation/expiry with real agreed dates for both pilots, including existing sessions and unpaid invoices.
- [ ] CONFIRM: whether a guided self-service manufacturer onboarding wizard is required beyond current administrator screens.

## 2. Subscription and SaaS billing

Existing: access periods, due-date suspension, offline settlements/corrections and retained history.

- [ ] CONFIGURE: actual plan terms, renewal dates, subscription taxes/invoice identities and operator authority.
- [ ] BUILD/CONFIRM: automatic recurring invoice generation, renewal/reminder workflows and customer billing self-service if required.
- [ ] VERIFY: real expiry/overdue/partial-payment/reactivation scenarios and billing communications.
- [ ] CONFIRM: online payment gateway integration; initial agreed scope did not require purchasing or enrolling in a payment provider.

## 3. Roles, permissions and approvals

Existing: Zentro company ceiling; manufacturer-owned custom roles and employee assignment; server-side module permissions plus tenant isolation.

- [ ] BUILD: separate Create/Edit/Submit/Approve/Cancel/Post/Export authority where required; current View/Manage/Export grouping does not provide that separation.
- [ ] BUILD: split Items and Customers/Suppliers access where business roles need separate permissions.
- [ ] BUILD/CONFIRM: safe delegation of HR/payroll/financial operations to approved employee roles. Current sensitive administration remains Manufacturer Admin.
- [ ] CONFIGURE: actual department roles, approval limits, independent reviewers and reporting-manager assignments.
- [ ] VERIFY: every menu, button, direct API and cross-company denial for those real assignments.

## 4. Identity, JWT and session management

Existing: password/email-code login, recovery, single active session, revocation and login-return validation.

- [ ] BUILD: uniform expiry redirection across financial pages; some financial screens retain manual sign-in links.
- [ ] CONFIRM/BUILD: inactivity policy and untouched-tab expiry handling; no uniform idle countdown exists.
- [ ] CONFIGURE/VERIFY: real SMTP OTP/recovery delivery, sender configuration, expiry/rate-limit and logout/session-replacement tests in the deployed environment.

## 5. Item, customer, vendor and opening-data masters

Existing: item categories, fixed base units, make/buy routes, tracking modes and reusable party records.

- [ ] CONFIGURE: verified product/material specifications, vendor/customer identities, locations, reorder values and actual tracking requirements.
- [ ] CONFIGURE/VERIFY: opening stock, lot/serial identities, customer/vendor balances and data reconciliation.
- [ ] BUILD/CONFIRM: custom units and controlled conversions, if required. TON/NOS conversion must not be invented.
- [ ] BUILD: persistent sales master references/provenance if master-linked reporting is required. Current commercial prefill copies values rather than saving permanent customer/item master FKs.
- [ ] VERIFY: legacy ERP data mapping/import and reconciliation; retaining original source does not prove all legacy data has been safely migrated.

## 6. Enquiry, quotation and sales orders

Existing: detailed enquiry-to-confirmation flow, quotation revisions, approvals, acceptance, retained draft-enquiry deletion and commercial snapshots.

- [ ] BUILD: explicit line fulfilment routes and persistent master integration.
- [ ] BUILD: quotation PDF email attachment; current email contains full HTML and printable HTML attachment.
- [ ] CONFIGURE: manufacturer-specific quotation/order formats, numbering and actual commercial terms.
- [ ] VERIFY: real quotation delivery/resend/failure handling and order amendment/cancellation scenarios.
- [ ] CONFIRM: additional enquiry follow-up/CRM ownership requirements; do not label a new CRM scope as already agreed without the missing discovery.

## 7. Engineering, drawings and BOM

Existing: order and standard BOMs, variants, drawings, review/customer evidence, revision and release controls.

- [ ] CONFIGURE: replace the Blue Star illustrative BOM quantities/material identities with approved engineered specifications and actual drawing evidence.
- [ ] BUILD: engineering/tracker gates that require BOMs only for relevant manufactured lines.
- [ ] BUILD/CONFIRM: engineering-change delta demand reconciliation/automation; current purchasing replacement requires explicit reconciliation.
- [ ] VERIFY: manufacturer-specific approval authority, revision propagation, bought-out/service exclusions and real drawing/BOM acceptance.
- [ ] CONFIRM: CAD-native preview/editing or customer approval portal, if required; currently controlled PDF/image evidence is provided.

## 8. Purchasing and supplier management

Existing: requests, vendor POs, partial inspection/receipts, returns and posting controls.

- [ ] BUILD: supplier invoice matching, payable balances, advances/payments, debit/credit-note and accounting integration.
- [ ] BUILD: procurement-to-direct-sales fulfilment for resale goods; service acceptance must feed service completion rather than artificial stock.
- [ ] BUILD/CONFIRM: separate vendor-owned quarantine/inspection-location handling if required; rejected receipt buckets already exist.
- [ ] CONFIGURE/VERIFY: actual vendor terms, rates, document formats and partial/short/return/revised-demand scenarios.

## 9. Inventory and costing

Existing: immutable movements, balances, locations, lot/serial validation, reservations, stock transfers and guarded postings.

- [ ] CONFIRM/BUILD: valuation method and material/WIP/finished-stock financial costing.
- [ ] BUILD: stock movement to accounting mapping and reconciled opening valuation.
- [ ] CONFIGURE: real stores, opening quantities, tracking identities and stock-control authority.
- [ ] VERIFY: stocktake, adjustments, reservations, returns and competing operations using representative real identities.
- [ ] CONFIRM: unit conversion, barcode/scan or advanced store features before adding scope.

## 10. Production and quality

Existing: released-BOM jobs, material reservation/issue/return, operations, consumption, scrap/rework, QC, partial finished receipts and closure.

- [ ] CONFIGURE: real operations/routings, operators, inspection/acceptance rules and made-component standards.
- [ ] BUILD: actual material/labour/overhead cost integration and manufacturing/accounting reconciliation.
- [ ] VERIFY: cross-module revision, shortage, partial completion, rejected/reworked output, cancellation and traceability scenarios for each manufacturer.
- [ ] CONFIRM: capacity scheduling, machine maintenance and advanced planning requirements; these should not be assumed from the basic production flow.

## 11. Packaging, logistics and delivery

Existing: finished-output packing/holds, dispatch stock posting, transit, partial delivery, proof, refused-goods returns/inspection and loss recording.

- [ ] BUILD: purchased/resale line packing and dispatch without artificial manufacturing output.
- [ ] BUILD: erection/installation/commissioning completion and customer service acceptance for applicable orders.
- [ ] BUILD: links to customer invoice/credit-note/financial reconciliation.
- [ ] CONFIGURE/VERIFY: manufacturer packing, dispatch and delivery documents; actual carrier/site workflows and exception acceptance.
- [ ] CONFIRM: statutory transport-document generation, carrier integration and warranty/service cases. Recording references is not generating those documents or integrating a carrier.

## 12. Customer billing and receivables

- [ ] BUILD: customer sales invoices linked to order/dispatch/service milestones.
- [ ] BUILD: advances, milestone/partial billing, receipts, allocation, outstanding/aging and credit notes/refunds as agreed.
- [ ] CONFIGURE/BUILD: accountant-approved tax treatment, invoice series/legal format and any required statutory export/integration.
- [ ] VERIFY: reconcile order, delivery, invoice, receipt and ledger totals, including mixed goods/services and returns.

## 13. Accounting and finance

Existing: books/years/chart, balanced journal drafts, evidence, reviews, manual posting/reversal and ledger/statement/trial balance APIs.

- [ ] CONFIGURE: actual chart, opening balances, valuation, account mappings, reviewers and posting/reversal authority.
- [ ] BUILD: automatic sales/purchase/inventory/payroll source postings; currently disabled.
- [ ] BUILD/CONFIRM: chart hierarchy, monthly close/reopen policies, profit-and-loss/balance-sheet and tax/report exports required by the accountant.
- [ ] VERIFY: finish manual posting/reversal browser acceptance and fresh recovered-source probe/full restore after the latest financial-authority changes.
- [ ] BUILD/CONFIRM: financial employee delegation and independent approval/limits.

## 14. Employee onboarding and employee administration

Existing: profiles/lifecycle, reporting managers, private joining checklist/documents, verification and completion.

- [ ] BUILD: restore the missing shared-menu entry for existing /workforce/ page and test dashboard/menu/direct-link consistency.
- [ ] CONFIGURE: actual joining checklists, required document categories, employee codes, contracts and reviewers. No company joining cases are currently configured.
- [ ] CONFIRM/BUILD: completed-case amendment/rejoining/offboarding, document expiry reminders and employment lifecycle policies beyond current activation controls.
- [ ] CONFIGURE/VERIFY: HR document access/retention and real employee joining walkthrough.

## 15. Attendance, leave and requests

Existing: workplaces/geofence, clock-in/out, private sessions and assigned-manager corrections; generic employee request review.

- [ ] CONFIGURE: actual sites, schedules/shifts, weekly off/holidays, grace and overtime/leave rules.
- [ ] BUILD: shift roster, leave balances/accrual, attendance-derived payable-day computation and policy-backed late/absence treatment.
- [ ] BUILD/CONFIRM: approved correction reversal/replacement and multiple corrected intervals per work date.
- [ ] VERIFY: actual phone GPS/permission/network failure, night shifts/time boundaries, correction and manager-assignment scenarios.
- [ ] NOTE: generic approved leave requests do not currently establish a full leave-balance/payroll entitlement engine.

## 16. Payroll

Existing: immutable policy snapshots, monthly manual paid-day calculations, explicit additions/deductions, independent approval and private approved employee statements.

- [ ] CONFIGURE: real policies, salary components, verified paid days, deductions and independent reviewers; working policy/run counts are0.
- [ ] BUILD: automatic salary structures, attendance/leave integration and accountant-approved statutory calculations/filings where required.
- [ ] BUILD: salary payment recording/allocation, bank outputs, payroll-to-ledger integration and PDF payslip export.
- [ ] BUILD/CONFIRM: arrears, loans/advances, bonuses, final settlement and safe correction/reversal of approved runs.
- [ ] VERIFY: payroll reconciliation and manufacturer/accountant acceptance. Approval does not mean payment.

## 17. Notifications, mail and background jobs

Existing: private request inbox, durable delivery/retry history and approved quotation outbox.

- [ ] CONFIGURE: SMTP/sender credentials locally; both quotation and notification email modes are disabled in the current application.
- [ ] VERIFY: Redis/Celery worker/beat, restart/retry/lease behavior and actual authorized SMTP delivery.
- [ ] BUILD: required manufacturing, stock, subscription and HR approval notifications beyond current request/quotation coverage.
- [ ] BUILD/CONFIRM: approved templates, reminders and delivery monitoring policy; quotation issue is a button-driven action, not automatic draft mail.

## 18. Dashboards, reporting and exports

Existing: refreshed manufacturer/employee dashboards, operational reports/CSV history and basic financial reports.

- [ ] BUILD: required sales/purchase aging, invoice/payment reconciliation, valuation/costing, leave/payroll and financial management reports.
- [ ] VERIFY: each displayed metric against underlying facts and each role's scope.
- [ ] VERIFY: exports, physical print layouts and exception-state dashboard totals.
- [ ] NOTE:29 October mobile/dashboard visual checks are not full authenticated application/pilot acceptance.

## 19. Shared UI, forms and documents

Existing: manufacturer brand palette, consistent header/collapsible menus, local Select2, shared datepicker, SweetAlert notices and supported private-file previews.

- [ ] BUILD/VERIFY: uniform server-error field focus/navigation, remaining native confirmations and screen-level consistency.
- [ ] VERIFY: dense tables, pagination, Select2, editable calendars, PDF/image preview and long documents on all active forms.
- [ ] VERIFY: keyboard/screen-reader, mobile forms, dark mode, real logos and physical document printing across modules.
- [ ] BUILD/CONFIGURE: final manufacturer-specific commercial/financial/operational document templates.

## 20. Data, security, deployment and final acceptance

- [ ] CONFIRM: missing discovery Rounds1–5/full four-module definitions and actual Aircare route; otherwise complete original scope cannot be certified.
- [ ] CONFIGURE/VERIFY: legacy imports, master/stock/financial openings, reconciliation and approved migration plan.
- [ ] VERIFY: latest complete regression baseline, API/menu/role/tenancy/authentication and load/concurrency acceptance. Today only system/migration/readiness checks were rerun.
- [ ] BUILD/VERIFY: reconcile obsolete deployment-template checks after the user's removal of platform/deploy; do not silently restore the deleted folder.
- [ ] CONFIGURE/VERIFY: actual Ubuntu, Nginx/Gunicorn, TLS/domain, private media/static handling, worker services, monitoring and supported dependencies.
- [ ] CONFIGURE/VERIFY: scheduled backups, retention, alerts, off-host protection and full fresh-host recovery, including current HR/financial authority and uploaded files.
- [ ] VERIFY: complete realistic Barge Cranes and Aircare orders with their nominated users, including shortages, revisions, partials, rejects/rework, returns, unpaid/expired access and accounting/HR outcomes. Obtain pilot sign-off before a production-readiness claim.

## Recommended sequence

1. Fix missing HR navigation and mixed-line fulfilment blockers.
2. Complete customer/supplier billing and accounting/costing integration.
3. Finish actual HR policies, leave/attendance automation and payroll outputs.
4. Refine action-level permissions and required reports/documents/notifications.
5. Configure real mail/background services, complete migration/recovery/security/mobile tests and manufacturer acceptance.

No percentage-complete estimate is provided: missing original discovery, business-policy decisions and unverified production operations make a reliable number unavailable.
