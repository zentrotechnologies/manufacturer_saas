# Quotation email

Open an approved or issued, unexpired quotation in Enquiries & sales. Customer email must already be present in the approved source. Click Send quotation email, verify the recipient and enter a reason. Drafts/rejected/superseded/expired quotations cannot send. Corrections to a locked quotation follow revision and approval, not silent recipient editing.

The durable queue stores the source version, customer recipient and exact quotation snapshot. It sends the full escaped HTML quotation and a printable HTML attachment; this increment does not generate a PDF attachment. Brand name/legal details and terms are included. No external customer portal is exposed.

Pending is queued, processing is claimed, local_saved is a local test file, sent is mail-transport acceptance, skipped means the source/access became ineligible, and uncertain means transport acceptance could not be established. Sent does not mean delivered to inbox or read. Duplicate active sends are blocked; the same client-request identifier replays the original result. An uncertain result is never automatically resent: check with the recipient before using explicit resend and reason.

After a real successful SMTP acceptance, the worker records issue when the source is still that approved version. Local-test delivery does not falsely mark the quotation issued. If the source has changed, transport history is retained without rewriting it. Mail failures do not approve or accept a quotation.

## Configuration

Real delivery is disabled by default. Set QUOTATION_EMAIL_ENABLED=1 in the existing single .env only after configuring EMAIL_BACKEND, EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL and exactly one of EMAIL_USE_TLS/EMAIL_USE_SSL. Enter credentials locally; do not paste them in chat. A verified sender/provider and appropriate manufacturer reply-to email are needed. Do not purchase a service for testing.

Celery beat queues a Commercial.tasks.send_quotations outbox scan every30 seconds. Start the configured Redis, worker and beat in the actual deployment; this turn did not prove their production operation. Existing background delivery must not be mistaken for immediate HTTP email.

For explicitly enabled DEBUG/file-backend local testing only, python manage.py deliver_quotations drains to the local email outbox. This never contacts customer SMTP. Production uses Celery. No email has been sent to the real customer during development tests.

## Shared form controls

Locally bundled Flatpickr4.6.13 provides calendars for date/datetime-local controls, including dynamically rendered forms. Shared file controls preview selected PDF/PNG/JPEG and offer authenticated preview for existing attachment/drawing/evidence/employee-document links. Unsupported file formats retain the download path. Object URLs and orphan calendars are cleaned up after rerenders. Native download, storage validation and tenant permissions remain authoritative.
