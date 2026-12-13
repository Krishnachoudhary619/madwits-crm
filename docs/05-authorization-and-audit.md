# Madweb CRM — Authorization and Audit Rules

**Version:** 2.0  
**Status:** Required behavior; session design approved (see `docs/02-technical-architecture.md` section 6)

> **v2.0 change note.** Roles and attribution are rewritten to match decisions C2 and C3 in `docs/10-gsheet-erp-parity-plan.md` section 0.

## 1. Single-shop model

Madweb CRM initially serves one printing shop. Multi-tenant shop support is out of scope.

## 2. Roles and permissions

Five roles: `OWNER`, `ACCOUNTANT`, `DESIGNER`, `PRODUCTION`, `OFFICE`.

`OWNER` holds every permission implicitly and is the only role allowed to:
- manage staff logins (create, update, reset password, force logout, delete with job reassignment),
- cancel a bill,
- view the profit report,
- edit masters, settings, departments, vendors, traders, special rates and credit limits,
- view backup history and download database backups.

The other four roles carry an explicit permission set drawn from this list:

`Dashboard`, `New Bill`, `Quotation`, `Customer Search`, `Sales Register`, `Edit Bill`, `Pending Work`, `Update Jobs`, `Assign Jobs`, `Payments`, `Expenses`, `Purchases`, `Reports`, `Cancellation Report`.

Role presets seed the set; the owner may then grant or revoke any individual permission. Implied grants must be documented and enforced consistently: `Edit Bill` implies `New Bill` and `Sales Register`; `New Bill` implies `Sales Register`; `Assign Jobs` implies `Pending Work` and `Update Jobs`.

A `PRODUCTION` user is mapped to a department, which filters their worklist. The mapping is an operational filter, not a permission.

Rules:
- Enforce every permission on the server, per endpoint. Hiding a control in the browser is not enforcement.
- Never return data the caller's permissions do not cover. Do not send the full dataset and filter in the client.
- Load the user and their current permissions from the database on each request. Do not trust a token claim.
- A permission change takes effect on the user's next request or next login; state which, and test it.

## 3. Dual attribution

Every attributable action records two identities.

**Operator** — the authenticated session user. Server-derived, never client-supplied. Stored on the history record and on the activity log.

**Attributed person** — who the shop treats as responsible. Defaults to the operator. The UI offers a dropdown of active users so the operator can change it.

For each successful job update:
- Store the operator's `users.id` and the attributed person's `users.id` as separate columns.
- Validate that the attributed user exists and is active.
- Preserve both references if either user is later deactivated.
- Do not replace the attributed person with the operator, and do not replace the operator with the attributed person.
- Do not use the attributed value to establish a session, determine a role or grant any permission.

A job also has an **assigned user**, meaning who the work is allotted to. Assignment is neither of the above and grants nothing.

The API provides active attribution choices without exposing credentials, password hashes, permissions or last-login data to callers who lack staff-management rights.

## 4. Authentication and owner-only staff creation

Each staff member has a personal login. See `docs/02-technical-architecture.md` section 6 for the session design.

Staff-management endpoints are owner-only and enforced server-side. A non-owner session must never succeed against user creation, listing, update, password reset, force-logout or deletion.

Password rules: 8 to 100 characters, securely hashed, never returned by any endpoint. Last login is recorded. Force-logout invalidates all of that user's sessions. Deleting a staff login requires typing the username to confirm, preserves their historical bills and activity, and reassigns or unassigns their open jobs.

Do not:
- Treat the attribution dropdown as authentication.
- Let a client submit its own role or permission set to escalate.
- Allow a non-owner to create staff accounts by calling the API directly.
- Use a hardcoded or publicly accessible default owner credential.
- Claim that a role dropdown alone is secure authorization.
- Trust a token role or permission claim without loading the current user from the database.

## 5. Status history

Every successful production change must create a record containing:
- Job ID.
- Previous status and previous department, nullable for the initial assignment.
- New status and new department.
- Operator user ID.
- Attributed user ID.
- Timestamp.
- Optional notes and a structured detail payload describing what changed (file path, vendor, vendor due, design charge).

Rules:
- Append a history record; do not overwrite previous entries.
- Update `jobs.current_stage_id` and insert history in one transaction.
- Failed transitions create no history record.
- Validate the target status is reachable from the current status for the job's department.
- Validate the attributed user is active at the time of the update.
- Protect against concurrent stage updates overwriting each other.
- History is read-only through normal operational APIs; corrections require a documented, authorized administrative process if ever needed.

## 5a. Activity audit

Separate from job history, record an append-only activity row for every state-changing request: timestamp, operator username, operator role, action name and the affected record reference. Logins, failed logins, document saves, payments, cancellations, permission changes and staff lifecycle events are all included. The log is readable by the owner and is never edited or deleted through operational APIs.

Document revisions and cancellations keep their own records: a revision stores the reason, the before and after state and both totals; a cancellation stores the reason, the adjustment type and the reversed amount.

## 6. User lifecycle

- Passwords must be securely hashed.
- Inactive users cannot authenticate.
- Inactive users do not appear in the attribution dropdown for new changes.
- Existing history continues to display the original user's name/identity.
- Avoid hard deletion of referenced users.
- Staff creation is Admin-only.
- The initial Admin must be provisioned securely through a documented command/process.

## 7. Authorization tests

At minimum, test:
- Owner can create staff; no other role can.
- Each of the fourteen permissions gates its endpoints, granted and revoked.
- A non-owner cannot cancel a bill, read the profit report or edit masters.
- A response never contains records the caller's permissions do not cover.
- Unauthenticated requests are handled according to the chosen session model.
- An attributed user cannot grant privileges, and inactive attributed users are rejected.
- Operator and attributed person are stored separately and both survive a later deactivation.
- Attribution is saved as selected, even when it differs from the operator.
- History is written only after a valid transition, and not at all after a failed one.
- No client-controlled field can elevate role, permissions or operator identity.
- Force-logout invalidates existing sessions.
- Deleting a staff login preserves their history and reassigns their open jobs.
