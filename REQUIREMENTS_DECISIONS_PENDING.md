# Remaining requirements and acceptance decisions

Revalidated25 October2026 against the current working copy and the accessible Define Platform Architecture conversation. This is a decision register, not a completion claim.

## Confirmed

- ZentroTechnologies LLP operates platform configuration. Barge Cranes and Aircare have separate manufacturer workspaces; future manufacturers use configuration rather than code forks.
- Barge's supplied12-stage enquiry-to-delivery route is authoritative. Aircare's detailed internal route has not been confirmed.
- Both manufacturers use INR and1 April–31 March financial years. Those two decisions are resolved.
- The original Round6 answer is Password and OTP login. It specifies available methods, not mandatory two-factor authentication. Email-only OTP is confirmed. Do not turn the earlier shorthand password plus OTP into an invented mandatory rule.
- Platform support sees manufacturer configuration only. Business access requires membership; deactivated employees require Manufacturer Admin reactivation. Any one assigned reporting manager may decide an employee request.
- PostgreSQL tenant filtering/RLS, JWT/single active session, local private file storage, branded HTML/CSS/JS/AJAX, pagination/local Select2, automated security tests and backups before releases are required.

## Decisions still needed

| Decision | Evidence currently missing | Consequence |
|---|---|---|
| Complete four-module definitions and original Rounds1–5 | Referenced conversation exposes six turns containing Rounds6–8 and final validation only; no older cursor or attachments | Cannot certify that the complete original application scope is implemented |
| Aircare operating route and approvals | Actual cooler/duct/site-installation process, inspection, commissioning and service rules | Current configurable manufacturing route remains provisional |
| Accounting prepare/approve/post permissions and self-approval | Named roles, separation rules and approval authority | Drafts/evidence/printing and explicitly configured administrator reviews available; real assignments, employee finance roles and posting/ledger integration remain incomplete |
| Tax/invoicing, valuation and source mappings | Manufacturer legal/invoice details, GST treatment, inventory valuation, accounts and approved openings | No automatic financial postings or tax-compliance claim |
| Attendance/payroll policy | Shifts, leave/overtime/pay rules and approval effects | Attendance recording does not establish payroll correctness |
| Manufacturing department/operator permissions | Which business actions each employee role may perform | Zentro company ceilings and Manufacturer Admin-owned custom roles/employee assignments are implemented in /permissions/. Supported manufacturing Manage and report Export may be delegated. Actual company role choices, finer Create/Edit/Approve/Cancel separation, separate Masters submenus and employee financial authority still require configuration or further implementation |
| Daily backup operations and recovery objectives | Schedule/window, retention, storage capacity, encryption/off-host destination and failure monitoring | On-demand local matched recovery is verified; daily scheduling and disaster-host protection remain incomplete |
| Production host/services | Real Ubuntu host, domain/TLS, Redis, SMTP/sender and restricted-role provisioning | Configuration validation and local tests do not prove deployment or message delivery |
| Manufacturer pilot acceptance | Real representative orders, exceptions and nominated reviewers for both companies | Automated representative lineage is not sign-off of each manufacturer's actual workflow |

## Independent work still possible

Known work can continue without inventing these decisions: deployment packaging and verification, broader concurrency/accessibility/mobile checks, retained-file/retry/security audits, traceability and operator guidance. Stop short of claiming policy-dependent financial/payroll behavior or full four-module completion. Record every new result in DEVELOPMENT_PROGRESS.md and preserve existing data.

Latest local evidence is tracked in DEVELOPMENT_PROGRESS.md rather than duplicating a mutable test count here. Backup portability now has client/version discovery and a real Windows recovery check; actual Ubuntu execution remains a required separate gate.


## Employee joining, reviewed corrections and manual payroll —27 October2026

Implemented private joining checklists/documents and administrator verification, assigned-manager attendance corrections retaining exact original session, immutable policy-backed monthly manual-attestation payroll, independent administrator review and private approved employee statements. Actual workdays/shifts/grace/leave/overtime/statutory inputs remain pending: the user's “yes” was not a set of numeric policies. Automatic attendance-derived pay, statutory PF/ESI/TDS calculation/filing, salary payments, approved payroll reopening and multi-interval/reversal correction rules remain further work. Employee document onboarding was explicitly confirmed. Quotation sending uses an approved-source button with explicit resend/history per the accepted recommendation; real SMTP and Redis/Celery acceptance remain pending. See the new guides and DEVELOPMENT_PROGRESS.md.
