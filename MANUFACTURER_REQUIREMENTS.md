# Pilot manufacturers and implementation direction

Recorded 23 October 2026 following approval of ERP_AUDIT_AND_MIGRATION_PLAN.md.

Platform operator: **ZentroTechnologies LLP**. Initial manufacturer workspaces:
**Barge Cranes** and **Aircare**. Future manufacturers must be onboarded through
configuration rather than copies of the application or manufacturer-name conditionals.

## Evidence and business assumptions

- Barge's supplied route is authoritative: enquiry → quotation → sales order →
  sales order confirmation → designing (general arrangement drawings) → BOM →
  procurement (vendor purchase and self-made) → raw inventory increment →
  production/raw inventory decrement → packaging/finished inventory → logistics → delivery.
- https://www.bargecranes.in/about-us.html describes custom-engineered EOT,
  gantry and jib cranes and identifies the operating company as Ramasa Cranes
  Pvt. Ltd. Keep the user's Barge Cranes workspace name; legal invoice details
  need manufacturer confirmation before configuration.
- https://aircaressi.com/ describes industrial/evaporative coolers, ducts,
  cooling/ventilation systems, design and site installation. Its wider product
  scope supports optional design/project/install stages. This is an architectural
  inference, not a confirmed internal Aircare workflow.
- The seeded Aircare route is a provisional assembly-oriented template.
  Confirm production, inspection, installation, commissioning and service steps
  with Aircare before enabling those business operations.

## General manufacturing design

Use configurable workflow versions and order snapshots. Future stage definitions
need required documents, responsible roles, approvals and completion conditions.
Business document states and physical inventory movements must be distinct from
the route display. Clicking Next must not silently purchase, consume or dispatch stock.

Add item types for raw material, purchased component, made component, subassembly,
finished product and service, with explicit units. Permit make, buy and mixed supply
routes. Keep product identity separate from machines/moulds: the retained ERP's
mandatory mould relationship is unsuitable as a universal manufacturing requirement.

Engineering-to-order needs order-specific specifications, revisioned GA drawings,
approval history and released BOMs. Repeatable assembly needs product variants,
versioned standard BOMs and work orders. Both should share item, purchasing,
inventory, production and delivery services.

Stock receipt increases owned stock; purchase-order approval does not. Material
issue decreases raw stock and records WIP/consumption. Self-made subassemblies
are received from manufacturing, not fabricated purchase invoices. Completion
receives finished goods; packing records packages and reservations without double
counting finished output. Dispatch reduces finished stock and delivery records proof.
These are proposed semantics requiring final process validation.

## Coding approach

Serve custom HTML/CSS/JS/AJAX through separate frontend apps; retain Django REST endpoints, PostgreSQL and a modular monolith.
Replace wildcard imports and duplicated request handling incrementally. Domain
services should be shared by views and APIs instead of calling the server over HTTP.
Use explicit serializer fields, tenant-scoped object resolution, action permissions,
Decimal arithmetic, atomic posting, stable balance locks and database constraints.
Do not mechanically extend unsafe legacy authentication or TrackingModel as the
complete audit trail.

## Original implementation boundary — 23 October 2026

The platform/ folder is a separate development copy. Enabled functionality:
manufacturer configuration, memberships, workflow templates, authenticated order
tracking, snapshot routes, revision checks and stage event history. Platform
superusers have no automatic business API access. No default credentials exist.

Legacy business routes are disabled. SQLite is local development only. Mandatory
PostgreSQL RLS, production identity/OTP, single-device access, subscriptions,
inventory posting, full ERP screens, notifications and deployment remain pending.
No existing database was migrated. The built-in Django user is a development
baseline; agree and implement the final identity schema before migrating real users.

Next milestone: secure identity and tenant foundation, PostgreSQL isolation tests,
then enquiry-to-confirmed-sales-order documents and the manufacturer workspace UI.


## Current status — 25 October 2026

The boundary above is the historical starting point. PostgreSQL cutover, tenant RLS/JWT, branded custom UI, masters, commercial/engineering/supply/production/packing/shipping milestones, subscription access, OTP/recovery, employee lifecycle/manager requests and durable request notifications have since been implemented and verified. See DEVELOPMENT_PROGRESS.md and MORNING_HANDOVER.md for current evidence and limits, including 240 combined PostgreSQL tests and final focused notification verification. The earlier no-migration/SQLite-only description is not the current application state. The original D: ERP source remains retained.

Missing discovery Rounds 1–5, full four-module definitions, actual Aircare operating details, accounting/valuation/RMA policies and attendance/payroll policies remain unresolved. Real Redis/SMTP, backup restore and deployment/pilot acceptance remain pending. Do not infer complete production readiness from individual milestones.
