# Employee requests and manager approvals

Use your assigned manufacturer account, then open Requests & approvals from the workspace or /requests/?manufacturer=<your-slug>. The company name, logo and color follow manufacturer branding. Global platform administration cannot bypass business approvals.

## Configure before using

A Manufacturer Admin must configure actual request types under Configure request types: name, verified policy/instructions, optional or required date range, availability and a detailed change reason. Types and configuration history paginate. No real policies, leave entitlements or request types were seeded automatically. Assign reporting managers in Employees & reporting. All selections use the local Select2 library.

## Employee workflow

1. Select an active request type, read its instructions, enter a meaningful subject, full justification, any applicable date range and preparation reason. Save a private draft.
2. Review the saved draft, then submit with a reason. Submission requires the configured dates and at least one active assigned reporting manager. The policy and current managers are captured for that revision; details freeze.
3. Before a manager decides, withdraw with a reason if corrections are needed. Rejected or withdrawn requests can reopen as a new draft revision. Save corrections and submit again to capture current policy/managers. Prior snapshots and decisions remain in paginated history.
4. Review the final decision and reason. Approved requests are final records and cannot be silently edited, withdrawn or reopened.

## Manager workflow

Choose Awaiting my review. Open the full submitted request, dates, policy and captured manager list. Any one captured manager who is still active and assigned can approve or reject with a detailed reason. A second simultaneous decision is rejected as stale. The requester cannot self-approve. Manufacturer Admin status alone does not authorize a decision. A manager added after submission is not automatically an approver; the requester must withdraw/reopen/resubmit when routing needs to change. Removed managers cannot decide. Private draft/revision-edit events are hidden from managers.

Administrators can review accessible requests using All accessible requests, but do not acquire approval authority unless assigned and captured. Managers' employee profile views redact private mobile/notes and do not expose private employee audit history.

## Verification and limitations

- 224 combined PostgreSQL tests passed in 69.860 seconds, including 12 request tests and a concurrent two-manager race with one winner. Forced-RLS tests now create and submit drafts under a restricted role, not just read maintenance-seeded records.
- Actual zentro_manufacturer_app rollback smoke passed type configuration, private draft, submission, two captured managers, admin-bypass rejection, first approval, stale second rejection and history. Existing real users/hashes compared unchanged afterward.
- Isolated browser passed employee draft/save/submit, manager inbox/approval, frozen Select2/details, private profile redaction, and type creation/history. Screenshots employee-request-submitted-preview.png, employee-request-approved-preview.png, request-type-configuration-preview.png, employee-manager-view-preview.png. Browser data were synthetic SQLite fixtures, not real PostgreSQL requests. Mobile/print/accessibility acceptance remains pending.
- Backups before request migrations: before_employee_requests_20261025_005918/database.dump (764096 bytes) and before_employee_requests_20261025_010015/database.dump (812996 bytes), archive listings verified. Applied EmployeeRequests 0001–0003 and limited runtime grants. Five tables force RLS; no runtime DELETE privileges. Database restore rehearsal remains pending.
- Restricted-role verification found and corrected new-row SELECT policy visibility and joined-row locking. No real policies/requests/approvers/events were created: final counts 0/0/0/0/0. Existing user/membership/profile counts remain 3/1/1.

This records request decisions. It does not calculate leave balances, attendance, overtime, payroll, tax, reimbursement payments or production/stock postings. Request attachments, approval reversal/cancellation after approval, manufacturing-specific notification integrations and those business-specific integrations remain pending. Request-event notifications and the durable outbox are now available; see NOTIFICATION_WORKFLOW_GUIDE.md. Actual policies and unavailable discovery Rounds 1–5 require validation. The entire application is not yet production-ready.
