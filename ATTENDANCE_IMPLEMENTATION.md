# GPS attendance — implementation in progress

Round6 explicitly requires GPS plus configurable workplace geofencing. Workplace configuration is available at /workplaces/ and clock-in/out at /attendance/ for controlled testing. Detailed shift, overtime, payroll, leave, correction and retention policies remain unconfirmed; real-device/manufacturer acceptance is still required.

## Clock-in/out ledger delivered — 25 October 2026

### GPS failure-path verification

Synthetic browser callbacks now also verify denied permission, unavailable location and timeout messages. Each failure leaves zero sessions, keeps ordinary Clock in enabled and hides uncertain-write Retry, because no write was sent. A subsequent synthetic fix records one arrival and departure normally, proving recovery after all three failures. No real hardware GPS request or browser permission grant occurred. Screenshot attendance-gps-timeout-preview.png.

The browser capability check now runs before collecting location and reports an actionable HTTPS/current-browser message when safe identifiers or location APIs are unavailable. JS syntax and Django checks passed. The unsupported-browser branch still needs its own explicit browser acceptance; actual hardware/OS permission behavior remains pending. QA tab33 closed, preview45626 stopped and independent inspection found no preview process or8001listener. Existing290 PostgreSQL regression evidence covers unchanged backend code; no new full-suite run is claimed for this frontend-only change.

The attendance register now defaults to **Paired attendance sessions** and can switch to **Raw attendance events**, both with pagination/date filters and local Select2. Sessions pair each original arrival with its departure using tenant/employee/session correlation in one SQL query. They show open/closed state and whole-second recorded elapsed intervals; open sessions have no elapsed total and reversed timestamps are flagged as a time discrepancy. Session responses omit precise GPS coordinates. This is elapsed observation time, not payable hours, overtime, break entitlement or approved attendance correction.

Session date filters select server-recorded arrivals; the paired departure reflects the current ledger even if it falls after the selected period. Raw-event filters select each event's receipt date. Five new tests cover pairing/no duplicates, employee privacy/admin scope, dates/invalid boundaries, interval/discrepancy display and actual restricted-role query. All19 attendance tests passed1.835s; full290 PostgreSQL tests passed93.255s, session25791 terminal0/test database destroyed. Applied-schema restricted-role report smoke passed with fixtures rolled back and original users/hashes unchanged.

Synthetic browser report checks passed13 sessions/25 raw events, independent page counts, open/closed presentation, view switching and admin employee scope. Screenshot attendance-session-report-preview.png. QA tab32 closed, preview21039 stopped; independent inspection found no preview/test process or8001listener. No migration/model changes or real workplace/punch records. Cross-midnight/manufacturer device acceptance, correction/retention and payroll rules remain pending.

Employees record only their own arrival/departure. Manufacturer Admins may view the tenant's register; employees cannot view another employee's records. The ledger is append-only, uses server receipt timestamps and pairs arrivals/departures with a session identifier. Each write has a client request UUID and payload fingerprint. An identical retry returns the existing result without requiring a new GPS fix; reusing the UUID with different evidence is rejected. Transaction advisory locks and PostgreSQL guards serialize simultaneous actions: two clock-ins have one winner.

Each clock-in freezes its exact workplace revision/geometry. Checkout validates against that snapshot even if the workplace is later changed or deactivated. Server and database independently validate location/accuracy/freshness. Database sets receipt time and calculated distance; users cannot edit/delete records or record attendance for another membership. One new forced-RLS table and composite employee/workplace tenant references bring the required baseline to73.

The custom branded screen requests location only after a Clock in/out action, uses remote local-Select2 workplace search and paginated date-filtered history, with manufacturer-admin scope selection. It retains an uncertain request in page memory and offers Retry the same request. It does not persist coordinates in browser storage. Keep the page open until an unknown outcome is resolved; if it was closed, refresh server attendance state before attempting another action. Browser coordinates are rounded to6 decimals and reported uncertainty rounded upward with a0.1m rounding margin.

Attendance0003/0004 were applied after verified archive before_attendance_punches_20261025_115304/database.dump (888537bytes), preserving users/hashes. Fourteen focused attendance tests passed1.500s. Full combined PostgreSQL suite passed285tests in91.424s, session83422 terminal0/test DB destroyed. Actual restricted-role clock-in/out/idempotency/conflict/status/admin-report smoke passed with fixtures rolled back. Final schema/model checks clean; true maintenance counts remain users3/workplaces0/events0/punches0 and runtime database gate passes73 tables.

Isolated browser used synthetic zero-coordinate GPS responses with no hardware location access or permission grant. It deliberately committed the first clock-in then returned503 outside the transaction, reproducing an uncertain network outcome. Retry returned that same record exactly once; checkout paired the session. Six synthetic sessions yielded12 records and working two-page pagination. Screenshot attendance-records-preview.png. QA tab31 closed, preview12538 stopped; independent inspection found no preview/test process or8001listener. Actual device GPS, location-denied/unavailable/timeout UI paths and full mobile/accessibility acceptance remain unverified.

Final matched backup/recovery passed under backup_platform, session28123 exit0: backups/restore_rehearsal_20261025_120127/verification.json verified with scratch database removed and recovered-source application probe passed. This is a local same-cluster recovery check, not a production-host disaster-recovery certification.

## Workplace configuration delivered — 25 October 2026

Manufacturer Admins can create/edit/deactivate named workplaces with address, explicit centre coordinates, radius and maximum GPS uncertainty. Every save requires a reason/current revision and retains an immutable exact snapshot. Case-insensitive names are tenant-unique. Employees see active workplace descriptions/boundaries without coordinates, editing or history. Platform users have no implicit business access.

Separate Attendance/Frontend_Attendance apps provide JSON APIs at /api/Attendance/<tenant>/workplaces/ and custom branded HTML/CSS/JS/AJAX at /workplaces/. Register/history use server pagination; every select uses local Select2. The form retains invalid input and shows server validation. Shared appearance/mobile navigation is integrated.

Attendance0001/0002 were applied after archive-verified backup before_workplaces_20261025_114001/database.dump (870200bytes). Two new forced-RLS tables, tenant-composite event references, minimal runtime grants, no DELETE policy, actor/exact-snapshot/append-only/revision guards and deferred audit requirements protect configuration. The required RLS baseline is now72 tables.

Five focused PostgreSQL workplace tests passed. Full combined suite passed276tests in88.174s (session29621 exit0/test DB destroyed). Actual restricted-role create/update/stale/history/redaction/permission smoke passed with every fixture rolled back and existing user hashes preserved. Helper corrections only: synthetic host allowlist, deferred audit check in the admin transaction context, and avoiding cleanup SQL after rollback was requested. Application security guards were not relaxed.

Browser verified12-row pagination, boundary revision100→150m, retained R0/R1/R2 snapshots, invalid uncertainty rejection, Select2 deactivation and employee11-active-site read-only view. Screenshot workplace-configuration-preview.png contains synthetic zero-coordinate fixtures, not real locations. QA tab30 closed and preview57603 stopped; independent inspection found no preview/test process or8001listener. No pending schema/model changes. Maintenance-owner counts confirm zero real workplace/history records; users remain3. Current runtime database gate passes72 forced-RLS tables.

## Implemented validation foundation

platform/backend/People/attendance_validation.py validates explicit workplace centre/radius/maximum accuracy and fresh client GPS evidence. Coordinates and accuracy must be finite, within geographic/numeric bounds and supplied with an aware capture timestamp. Server time is retained separately; fixes older than120 seconds or more than15 seconds ahead are rejected. These are technical freshness tolerances, not attendance/payroll policy.

Distance is calculated server-side using the mean-Earth-radius haversine formula. Client-provided distance fields are rejected. The entire reported uncertainty circle must fit inside the configured radius; rounding displayed distance never widens the acceptance boundary. Maximum allowed uncertainty must not exceed the configured radius. No manufacturer coordinate, workplace radius or actual employee location was seeded.

Seven focused tests passed: inside evidence/snapshot, outside/uncertain boundary, NaN/infinity/boolean/range rejection, inaccurate/stale/future/naive timestamps, strict evidence fields, configuration bounds, antimeridian/antipodal distance stability. No database or browser permission was used by these tests.

GPS data is client evidence and can be spoofed; this feature must never be presented as verified physical presence or anti-fraud proof. Do not log raw coordinates. Location storage, retention and role access must be implemented deliberately with the remaining attendance work.

## Remaining before enabling attendance

1. Delivered: tenant-owned workplace configuration with revision/conflict checks and immutable change history. Administrators still need to supply actual site values before GPS attendance use.
2. Delivered for controlled testing: private employee clock-in/out ledger, server timestamps, idempotent retries, alternating state, concurrent locking and original-site snapshot checkout. Approved corrections/forgotten clock-out handling still require a policy-backed workflow.
3. Delivered: PostgreSQL forced RLS, composite tenant references, actor/transition/geometry guards and restricted-runtime tests. Future correction/retention schemas must preserve the same protections.
4. Delivered for representative desktop testing: branded HTML/CSS/JS/AJAX workplace and employee screens, pagination/local Select2, explicit GPS action and uncertain-outcome retry. Actual hardware/location-permission failure paths and full responsive acceptance remain required.
5. Actual browser/device GPS acceptance, privacy/retention decisions and manufacturer policy confirmation. Do not calculate pay, overtime, leave deductions or disciplinary outcomes from this foundation.
