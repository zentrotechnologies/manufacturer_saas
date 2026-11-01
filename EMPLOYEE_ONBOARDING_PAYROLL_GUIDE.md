# Employee onboarding, attendance corrections and payroll

Open /workforce/?manufacturer=barge-cranes or the manufacturer's Onboarding & payroll menu. Use that manufacturer's account. Zentro administration does not gain access to private HR records.

## Employee joining

1. Create the account/work profile in People & reporting. Set an employee code, designation and actual joining date; assign reporting managers.
2. Open Onboarding & payroll > Employee joining > Create. Select the existing employee; enter the joining date and company checklist. Required is a completion gate; Completed is an explicit administrator attestation.
3. Enter document categories only when actually needed, e.g. Appointment letter. A required task with a category needs a verified file in that category. No Aadhaar, bank or other sensitive documents are universally required by this software.
4. Save. The employee can view their own case and upload required documents; only Manufacturer Admin can verify, reject or withdraw them and complete the checklist. PDF/PNG/JPEG up to10 MB, at most40 retained files. Images are normalized and stored checksums verified on download. Original files/history are private and retained; completed joining is frozen.
5. Selected files preview before upload; Preview beside a stored attachment fetches it through the authenticated download endpoint. Files do not use public media URLs. Preview does not mean uploaded or verified.
6. Complete joining after actual induction and required document verification. Joining completion does not silently change account roles, password or membership activation.

## Attendance correction

Employees request a correction for a past work date, corrected arrival/departure and detailed reason. Intervals must be positive, at most24 hours, and cannot be in the future. One submitted/approved correction is permitted per employee/work date in this initial workflow. The latest original arrival for that selected work date is linked when present; if neither punch exists, the approved interval is retained for payroll reconciliation but does not fabricate GPS punches.

Any currently assigned active reporting manager other than the requesting employee may approve/reject. The employee may withdraw a submitted request. Manufacturer Admin has no bypass unless actually assigned as the employee's manager. Source values and completed decisions are immutable. Corrections are shown separately in attendance sessions, retain original arrival and correction reference, and can close that exact forgotten-clock-out session. A new arrival is not closed by an old correction. Original GPS evidence is not overwritten.

Approved correction reversal/replacement, multiple corrected intervals in one work date, payroll reopening after approval, shift rosters and automated leave/late deductions are not implemented in this increment. Obtain the corresponding business rules before extending these controls.

## Payroll policy and monthly run

No real policy, salary, deduction or opening balance has been seeded. The user's answers confirmed INR and April–March, but not shift/weekly-off/grace/overtime/leave/statutory rules. These remain pending.

1. Manufacturer Admin creates an immutable payroll policy: effective date, salary divisor1–31, shift minutes, weekly-off instructions, overtime hourly rate, leave instructions, late/grace instructions, statutory instructions and HR/accountant authorization reference. Changes require a new policy record.
2. Create a monthly payroll using the first day of the month and an effective policy. The policy is frozen into that run. One run per manufacturer/month.
3. Add an employee who has completed joining. Enter monthly base salary, verified paid days, eligible overtime hours, named additions/deductions and attendance/leave reconciliation reference. The server captures original punches and approved correction facts. Pending corrections block entry/submission; changed approved corrections require recalculation before approval.
4. Calculation: monthly salary × paid days ÷ saved divisor (rounded to paise), plus overtime hours × saved hourly rate (rounded), plus explicit additions, minus explicit deductions. Paid days cannot exceed divisor; negative net is blocked. The rate does not determine overtime eligibility. No automatic PF/ESI/TDS, leave accrual, lateness, holidays or paid-day inference is claimed.
5. Save entries. Mistaken entries can be removed from a draft without losing stored calculation/history; adding the employee again reuses that retained entry.
6. Submit the completed draft. A different Manufacturer Admin who has not contributed to the calculation approves/rejects. A rejected run can reopen for correction; approved runs are frozen. No invented reviewer is created if only one administrator exists.
7. Employees see only their own included statements after approval. Salary approval does not transfer money, create bank files, record salary payment or post general-ledger entries. Statutory filings, automatic salary structures, loans/advances, arrears, settlement and payslip PDF export remain further work.

## Verification and limits

See DEVELOPMENT_PROGRESS.md for final test counts, backup paths, applied-schema restricted-role evidence and browser screenshots. Existing real employee/financial records are preserved. No real employee joining, payroll policy/run or customer email delivery was seeded. GPS evidence is not proof against device spoofing. Manufacturer-specific HR policy and real-device/mobile acceptance remain required.
