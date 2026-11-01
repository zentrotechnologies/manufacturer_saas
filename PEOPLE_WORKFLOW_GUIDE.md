# Employee workflow testing

Open the normal application and sign in with your existing assigned Manufacturer Admin account. Use Employees & reporting in the manufacturer workspace. Do not use Django admin to change memberships.

1. Review the employee register and create an employee with real approved identity details, a strong initial password and a unique employee code where applicable. Email/mobile must not collide with another account. No new real employee was created by the verification fixtures.
2. Edit work profile details; identity/contact changes require your current password. Review the saved history.
3. Assign active reporting managers with a reason. Self-management and reporting cycles are rejected. Historical assignments remain visible when ended.
4. Deactivate an employee with your current password and a reason. Existing sessions and pending codes are revoked; reporting lines end.
5. Reactivate as Manufacturer Admin. The employee must sign in again; assign appropriate managers again deliberately. Global platform access does not bypass this control.
6. Use administrator password reset only for an eligible single-manufacturer employee, with confirmation, password validation and a recorded reason.

Global platform administrators can select a manufacturer in Accounts and explicitly assign an existing unassigned normal account. This preserves its existing password and cannot reassign or reactivate an existing membership. Assignment passed focused API tests, actual restricted-role rollback verification and the isolated browser flow. Existing real users were not automatically assigned.

Managers receive limited work-profile visibility; private notes/mobile and private audit history are not exposed. Requests & approvals is now available at /requests/. See EMPLOYEE_REQUESTS_GUIDE.md for configurable policies, manager decisions and revision testing.

See DEVELOPMENT_PROGRESS.md for backup, migration, verification evidence and limitations. Actual mail delivery requires configured SMTP. The entire application is not yet production-ready.
