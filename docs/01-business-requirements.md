# Madweb CRM — Business Requirements

**Version:** 2.0  
**Status:** Baseline for implementation  
**Business model:** One retail printing shop using one shared system

> **v2.0 change note.** The shop built and ran its own Google Sheets ERP for a month. Sections 3, 6, 7, 8 and 13 below are rewritten to match it. The analysis, the eight approved decisions and the phase plan live in `docs/10-gsheet-erp-parity-plan.md`; the visual specification lives in `docs/11-ui-design-spec.md`. Where this document and `docs/10` disagree, `docs/10` section 0 is the decision of record.

## 1. Purpose and problem

The shop provides multiple printing services, such as visiting cards, banners, stickers, labels, printed cups, brochures and custom printing. Customer requests are currently recorded in Google Sheets with limited details and a simple done/not-done indicator.

The shop loses track of inquiries, does not reliably follow up with customers comparing prices, has limited visibility into production progress, and needs a simple way to track payments.

Madweb CRM centralizes customer records, inquiries, quotations, confirmed jobs, configurable production stages, status history and payments. It must remain a lightweight CRM, not an ERP.

## 2. Business objectives

The system must let the shop:
1. Record customer inquiries, including those that never become orders.
2. Search customers and see their job history.
3. Track quotations awaiting a customer decision.
4. Identify follow-ups due and overdue.
5. Convert an accepted quotation into a confirmed order without duplicating the job.
6. Track production using category-specific configurable stages.
7. Record which owner/staff member was selected as responsible for a stage update.
8. Record advances and partial payments.
9. Calculate paid amounts and outstanding balances.
10. See dashboard summaries for inquiries, orders, stages, categories and payments.

## 3. Users and permissions

There are five roles: `OWNER`, `ACCOUNTANT`, `DESIGNER`, `PRODUCTION`, `OFFICE`.

- `OWNER` has every permission implicitly and is the only role that can manage staff logins, cancel a bill, see the profit report, and edit masters and settings.
- The other four roles carry an explicit permission set. Role presets fill it; the owner may then grant or revoke any individual permission.
- The permission list is: Dashboard, New Bill, Quotation, Customer Search, Sales Register, Edit Bill, Pending Work, Update Jobs, Assign Jobs, Payments, Expenses, Purchases, Reports, Cancellation Report.
- A `PRODUCTION` user is mapped to a department, which filters their production worklist.
- Permissions are enforced on the server for every endpoint. Hiding a control in the browser is not enforcement.
- The application is for one shop; multi-tenant shop support is out of scope.

### Attribution

Every attributable action records **two** identities:

1. **Operator** — the authenticated user who performed the action. Always the session identity. Never client-supplied.
2. **Attributed person** — who the shop considers responsible for the work. Defaults to the operator and may be changed through a dropdown of active users.

The attributed person is stored in the job status history alongside the operator. The attributed person must not be used to grant permissions, establish a session or impersonate an account. Validate that they exist and are active at the time of the update.

Jobs additionally carry an **assigned user**, which is who the work is allotted to. Assignment is a separate concept from both of the above.

The release must not require every employee to have a personal login solely to make attribution work, and must not silently weaken owner-only staff creation.

## 4. Customer management

A customer record supports:
- UUID identifier.
- Name.
- Phone number stored as text, preserving leading zeros and country codes.
- Optional business name.
- Optional address.
- Optional general notes.
- Created and updated timestamps.
- Active/archived state if needed by the approved design.

A customer can have multiple jobs. Search customers by name and phone. Do not automatically create a duplicate customer for every new inquiry.

## 5. Printing categories

Categories are database records, not hardcoded application branches. Examples:
- Visiting Cards
- Banners
- Stickers
- Labels
- Printed Cups
- Brochures
- Other / Custom Printing

Categories can be created and deactivated. Historical jobs must retain their category reference. Category/workflow administration permissions must be consistent with the approved authorization document; do not invent Admin-only restrictions.

## 6. Enquiries, documents and jobs

The system has three record types, in this order.

### 6.1 Enquiry

A pre-document lead: customer, phone, product, specification, quantity, committed rate, follow-up date, note and the staff member who took it. Statuses: `NEW_ENQUIRY`, `FOLLOW_UP_PENDING`, `CUSTOMER_REVISITED`, `ORDER_CONFIRMED`, `ORDER_LOST`, `ON_HOLD`, `NO_RESPONSE`. An enquiry converts into a document without re-keying. Enquiries that never convert are retained for reporting.

### 6.2 Document — the central record

A document is either a **quotation** or a **bill**, and carries many line items. It supports:
- UUID and a human-readable number allocated inside the saving transaction, never by `MAX(...) + 1`.
- Document type and status (`ACTIVE`, `CANCELLED`).
- Customer reference, with the customer's address captured on the document.
- Document date and delivery date.
- Derived total, derived amount received and derived balance.
- Created and updated timestamps, operator and attributed person.

A line item supports:
- Description and an optional product reference.
- Size text, width, height and unit (`mm`, `cm`, `inch`, `ft`).
- Rate type (`PIECE`, `SQ_FT`, `SQ_IN`, `JOB`).
- Quantity, unit rate and a rupee discount.
- Material and finish text.
- A design charge.
- A target department.
- A derived line amount.

Line amount is `max(0, quantity × rate × area − discount)`, where `area` is 1 for `PIECE` and `JOB`, and is `width × height` converted through inches for `SQ_FT` and `SQ_IN`. Money is decimal, never floating point.

An issued bill is immutable. A correction creates a revision record holding the reason, the before and after state, and both totals. A cancellation records the reason and the payment adjustment type.

### 6.3 Job — one per document line

Confirming a bill creates one production job per line item, in the same transaction. A job is never created separately from its line, so no import or reconciliation step is needed. A job supports:
- UUID and a human-readable job number derived from the bill number and line position.
- References to its document, document line and customer.
- Current department and current production status.
- Assigned user, artwork or design file location, vendor and vendor due date.
- Final design charge, which flows back onto the bill as a derived amount rather than as an injected extra line.
- A customer-informed flag.
- Due date, notes, timestamps.

Common fields are typed database columns. JSONB is used only for product-specific detail that genuinely varies.

## 7. Inquiry lifecycle

The lifecycle is distinct from the production stage. The initial status set should support:
- `NEW_INQUIRY`
- `QUOTATION_PREPARED`
- `AWAITING_CONFIRMATION`
- `CONFIRMED`
- `COMPLETED`
- `LOST`
- `CANCELLED`

The allowed transitions must be implemented and documented in the API contract. A quotation not accepted by the customer must not enter production.

When confirmed, the existing job becomes an order and is assigned the configured initial production stage for its category. When production reaches the category's final stage, the existing job's order status becomes `COMPLETED`. Moving the job off the final stage returns it to `CONFIRMED`. Payments may still be recorded on completed orders. Lost and cancelled jobs remain available for historical reporting. Notes/reasons for lost inquiries should be recordable.

A completed order can generate a bill PDF (shop name, customer, stationery/category, amount, paid and balance) for WhatsApp share. This uses the device share sheet or WhatsApp text; it is not a WhatsApp Business API integration.

## 8. Production workflow

Production has two independent axes.

### 8.1 Status — a fixed machine

```
DESIGN_PENDING → DESIGNING → APPROVAL_PENDING → APPROVED → QUEUED
QUEUED → PRINTING → FINISHING → READY            (in-house)
QUEUED → FILE_SENT → IN_PRODUCTION → DISPATCHED → RECEIVED → READY   (outsourced)
QUEUED → READY                                    (direct delivery)
READY → DELIVERED
```

Allowed transitions are explicit and enforced server-side. Two deliberate exceptions exist:
- **Direct Ready** jumps to `READY` from any intermediate status, behind an explicit confirmation that the physical work is complete.
- **Design Ready** records the final design charge, the design file location and the destination department in one action, and moves the job out of designing.

`READY` jobs that have not yet been reported to the customer form the call-pending worklist. Marking the customer as informed is a separate action from delivery.

### 8.2 Department — configurable

Departments are database records, not hardcoded branches. The initial set is Designing, Digital Printing, Flex & Vinyl, Outsource and Direct Delivery. The owner can add, rename and deactivate departments. A department referenced by a job must not be hard-deleted.

Routing a job sets its department and, for outsourced work, its vendor and vendor due date. Vendors are database records. Which statuses are reachable depends on the department, as shown in 8.1.

The per-category `workflow_stages` model from version 1.0 is retired. Existing stage data is migrated, not dropped.

## 9. Job status history

Every successful production-stage change creates a history record containing:
- Job reference.
- Previous stage (nullable for initial assignment).
- New stage.
- Selected attribution user.
- Timestamp.
- Optional notes.

Validate that the selected attribution user exists and is active. The current job stage and history row must be updated in one database transaction. Failed updates must not create misleading history. History must be retained and presented chronologically.

## 10. Payments

A job may have multiple payment records. Each payment includes amount, payment method (cash, UPI, bank transfer or another configured value), paid timestamp, optional transaction reference and notes.

Calculate from valid payment records:
- Total paid.
- Outstanding balance.
- Payment status: `UNPAID`, `PARTIALLY_PAID`, or `PAID`.

Outstanding balance is final agreed amount minus valid payments received. Use decimal/numeric database types, never floating point for money. Define overpayment/refund handling before implementing those cases; do not invent the policy. Production completion is independent of payment completion.

Payment gateway integration, bank reconciliation, GST accounting and a full accounting ledger are out of scope.

## 11. Dashboard and reporting

Support:
- Open inquiries.
- Quotations awaiting confirmation.
- Follow-ups due today and overdue.
- Confirmed jobs in production.
- Jobs grouped by current production stage.
- Completed jobs in a selected period.
- Inquiry-to-order conversion rate.
- Open quotation pipeline value.
- Payments received in a selected period.
- Outstanding balances on confirmed jobs.
- Job counts grouped by printing category.

All figures must be calculated from real database records with documented definitions and consistent timezone/date boundaries. Do not hardcode dashboard figures.

## 12. Initial scope

- Customer management.
- Inquiry/job lifecycle and quotations.
- Dynamic printing categories and workflows.
- Job status history and selected-person attribution.
- Payments and balance calculation.
- Admin/Staff roles and Admin-only staff creation.
- Search, filters, sorting and pagination.
- Dashboard summary APIs.
- Dockerized backend and PostgreSQL.
- Version-controlled database migrations.
- Automated tests and API documentation.

## 13. Scope

### 13.1 In scope (approved in `docs/10` section 0)

Beyond the version 1.0 scope: multi-line bills and quotations, bill revision and cancellation with refund handling, enquiries, department and vendor routing, previous-price lookup, customer special rates, credit limits, discount approvals, expenses, purchases and purchase rates, trader accounts and the unbilled trader work ledger, costing tools, A5 invoice/quotation/job-card/receipt printing, WhatsApp share by `wa.me` deep link, and a full activity audit trail.

### 13.2 Out of scope unless separately approved

- Inventory and raw-material stock.
- Payroll or attendance.
- GST and tax of any kind. Prices are exclusive of GST and that remains a printed note only. See the accepted risk in `docs/10` section 0.
- Automated or API-based messaging. WhatsApp is a deep link the operator sends by hand.
- Online payment collection.
- Customer self-service portal and tokenised public links.
- Multi-shop tenancy.
- Advanced production scheduling.
- AI-generated quotations or any model-backed feature.
- Any other unrequested feature.

## 14. Delivery requirements

Backend and database must be completed before frontend development. PostgreSQL runs in Docker with persistent storage. Schema changes use version-controlled migrations. Application startup must not reset or recreate existing tables. Secrets are kept out of source control. APIs validate data and enforce rules server-side.

## 15. Backend definition of done

1. Docker API and PostgreSQL start reliably.
2. Database persists across container restarts.
3. Migrations create the schema on an empty database.
4. Admin/Staff permissions work as specified.
5. Admin can create staff; Staff cannot.
6. Customers and jobs can be created, searched and updated.
7. Confirmation preserves the existing job record.
8. Category workflows are configurable and enforced.
9. Successful stage changes write correct history atomically.
10. Selected attribution person is saved and validated.
11. Multiple payments and balances work correctly.
12. Dashboard metrics use real data.
13. Critical business rules have automated tests.
14. API docs and setup instructions are accurate.
15. Frontend work has not begun until acceptance criteria pass.

## 16. Change control

This document is the business source of truth. If requirements are ambiguous or documents conflict, report the issue and ask for clarification before making a business-critical decision. Distinguish confirmed requirements from recommendations and unresolved decisions. Update this document and related technical documents only for approved changes.
