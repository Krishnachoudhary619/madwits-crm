# Madweb CRM — API Contract

**Version:** 2.0  
**Status:** Sections 1–9 describe the shipped v1 surface. Section 10 defines the v2 surface approved in `docs/10-gsheet-erp-parity-plan.md` section 0.

## 1. General conventions

- Base path: `/api/v1`.
- JSON request and response bodies.
- UUID identifiers.
- ISO 8601 timestamps with timezone offsets; store timestamps in PostgreSQL as `TIMESTAMPTZ`.
- Use Pydantic schemas for validation.
- Paginate collection endpoints.
- Do not return password hashes, secrets or internal ORM-only fields.
- Keep OpenAPI/Swagger documentation synchronized with implementation.
- Authentication/session requirements follow `docs/05-authorization-and-audit.md`.

A consistent error shape is recommended:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The requested operation is invalid.",
    "details": []
  }
}
```

Do not expose stack traces or sensitive database details in client errors.

## 2. Authentication and users

Approved endpoints under the session design in `docs/02-technical-architecture.md` section 6:
- `POST /auth/login` — public; returns a Bearer JWT.
- `POST /auth/logout` — authenticated; client must discard the token.
- `GET /auth/me` — authenticated Admin or Staff.
- `GET /users/attribution-options` — authenticated Admin or Staff; active users only.
- `GET /users` — Admin only; paginated directory listing.
- `POST /users` — Admin only; always creates Staff. `role` is not accepted.
- `PATCH /users/{user_id}` — Admin only; `display_name`, `password`, `is_active`. Role cannot be changed.

`GET /users/attribution-options` returns active owner/Admin and staff entries suitable for the status attribution dropdown. It must not expose passwords or security-sensitive fields.

The attribution endpoint is not an authorization mechanism. Staff creation must remain protected server-side.

## 3. Customers

- `POST /customers` — create customer.
- `GET /customers` — list/search customers; support `q`, pagination (`page`, `page_size`) and allowlisted sorting (`sort=name|phone|created_at`, `order=asc|desc`).
- `GET /customers/{customer_id}` — customer details.
- `PATCH /customers/{customer_id}` — update customer, including `is_active`.
- `GET /customers/{customer_id}/jobs` — customer job history (read-only).

Search by name and phone. Phone numbers are not unique. Customers are archived with `is_active=false`; there is no hard-delete endpoint.

## 4. Printing categories and stages

Categories:
- `GET /print-categories`
- `POST /print-categories`
- `GET /print-categories/{category_id}`
- `PATCH /print-categories/{category_id}`

Stages:
- `GET /print-categories/{category_id}/stages`
- `POST /print-categories/{category_id}/stages`
- `PATCH /workflow-stages/{stage_id}`
- `POST /workflow-stages/{stage_id}/deactivate` (or an equivalent documented PATCH)

The API must validate sequence, initial/final stage configuration and stage references. Do not hard-delete referenced stages; deactivate them. Admin and Staff may configure customers, categories and stages. An active category with any active stages must have exactly one active initial stage and one active final stage. Activating a category requires that complete workflow. The first stage of an active category should be both initial and final; later stages can be inserted and the final/initial flags transferred by PATCH.

## 5. Jobs

Admin and Staff may use all job endpoints. Staff still cannot access staff-management endpoints.

- `POST /jobs` — create an inquiry (`NEW_INQUIRY`). The server assigns a unique job number; clients cannot supply one.
- `GET /jobs` — list/search/filter jobs.
- `GET /jobs/{job_id}` — job detail.
- `PATCH /jobs/{job_id}` — update permitted job fields. Does not change `lead_status`, `customer_id`, `category_id` or `job_number`.
- `POST /jobs/{job_id}/quotation` — save quotation details and move the existing job to `QUOTATION_PREPARED`, or to `AWAITING_CONFIRMATION` when `awaiting_confirmation` is true.
- `POST /jobs/{job_id}/confirm` — confirm the existing job, copy `quoted_amount` into `final_amount` when final amount is omitted, assign the category's active initial production stage, and append history. Requires `updated_by_user_id`.
- `POST /jobs/{job_id}/mark-lost` — mark lost with optional reason/notes.
- `POST /jobs/{job_id}/cancel` — cancel according to the lifecycle rules.
- `POST /jobs/{job_id}/stage` — update production stage and append status history.
- `GET /jobs/{job_id}/history` — chronological stage history.

Job numbers use the unique scheme `MW-YYYYMMDD-XXXXXXXX` (UTC date plus eight hex characters). Sequential `MAX(job_number) + 1` is not used.

There is no completed-at column in the approved schema, so completed-date filtering is not implemented.

### Inquiry lifecycle transitions

| From | Allowed targets |
| --- | --- |
| `NEW_INQUIRY` | `QUOTATION_PREPARED`, `AWAITING_CONFIRMATION`, `LOST`, `CANCELLED` |
| `QUOTATION_PREPARED` | `AWAITING_CONFIRMATION`, `CONFIRMED`, `LOST`, `CANCELLED` |
| `AWAITING_CONFIRMATION` | `QUOTATION_PREPARED` (quotation revised), `CONFIRMED`, `LOST`, `CANCELLED` |
| `CONFIRMED` | `COMPLETED`, `CANCELLED` |
| `COMPLETED` | `CONFIRMED`, `CANCELLED` |
| `LOST` | none |
| `CANCELLED` | none |

`COMPLETED` is set automatically when a confirmed or completed job is moved onto the category's active final stage, including confirmation onto a stage that is both initial and final. Moving off that final stage returns the job to `CONFIRMED`. Reopening `LOST` or `CANCELLED` is not implemented. A quotation that has not been confirmed must not receive a production stage.

### Production-stage rules

Confirmed and completed jobs may move to the previous or next *active* stage in the job's category workflow, or directly to that category's active final stage. Cross-category stages, inactive stages, unconfirmed jobs and skipped intermediate non-final stages are rejected with `409`.

`updated_by_user_id` is the selected attribution person, not the authenticated operator. The backend validates that the selected user exists and is active. Invalid attribution returns `400` and writes no history. Job stage and history are committed in one transaction.

Concurrency: `POST /jobs/{job_id}/stage` accepts optional `expected_current_stage_id`. When provided and it does not match the job's current stage, the API returns `409` and makes no change.

### Stage update request example

```json
{
  "to_stage_id": "UUID",
  "updated_by_user_id": "UUID",
  "expected_current_stage_id": "UUID",
  "notes": "Artwork approved by customer"
}
```

`GET /jobs` filters:
- `q` — job number, title, customer name or phone.
- `customer_id`, `category_id`, `lead_status` (repeatable), `current_stage_id`.
- `created_from`, `created_to`, `due_from`, `due_to`.
- `follow_up_overdue=true` — `next_follow_up_at` is set and not after now.
- pagination (`page`, `page_size`) and allowlisted sorting (`sort=created_at|updated_at|due_date|next_follow_up_at|job_number|title`, `order=asc|desc`).

## 6. Payments

Admin and Staff may use all payment endpoints. There is no payment delete, void, refund or correction endpoint.

- `POST /jobs/{job_id}/payments` — record a payment against a **confirmed or completed** job.
- `GET /jobs/{job_id}/payments` — payment history plus the derived balance snapshot.
- `GET /jobs/{job_id}/balance` — amount due, total paid, outstanding balance and derived payment status.
- `GET /payments` — filtered payment list (`job_id`, `payment_method`, `paid_from`, `paid_to`, pagination).

Request fields for `POST /jobs/{job_id}/payments`:
- `amount` — positive `NUMERIC(12,2)` decimal string/number. Greater than zero.
- `payment_method` — `CASH`, `UPI` or `BANK_TRANSFER`.
- `paid_at` — timezone-aware timestamp.
- `reference_number` — optional.
- `notes` — optional.

Amount due is the job's `final_amount`. Total paid is the sum of payment rows. Outstanding balance is amount due minus total paid. Derived status:
- `UNPAID` when total paid is zero and amount due is greater than zero.
- `PARTIALLY_PAID` when total paid is greater than zero and less than amount due.
- `PAID` when total paid equals amount due.

The client cannot submit payment totals or payment status; the backend calculates them. Payments are append-only.

A payment that would make total paid exceed amount due is rejected with `409`. Refunds, voids, overpayments and payment-idempotency keys are not implemented; those policies are still unresolved.

## 7. Dashboard

Admin and Staff may use all dashboard endpoints. Calendar dates and "today" use `SHOP_TIMEZONE` (default `Asia/Kolkata`). Stored timestamps remain `TIMESTAMPTZ`. A requested date range is inclusive of both calendar dates in that timezone and is applied as `[start_at, end_at)`. When `from_date` and `to_date` are omitted, the period is the current shop-local month through today.

- `GET /dashboard/summary` — snapshot pipeline metrics plus period metrics.
- `GET /dashboard/jobs-by-stage` — in-progress `CONFIRMED` jobs grouped by current active production stage (zero counts included). Completed orders are omitted.
- `GET /dashboard/jobs-by-category` — job counts per print category, including confirmed / in-production / completed split.
- `GET /dashboard/payments-summary` — payment totals in the requested period, including per-method breakdown.

`GET /dashboard/summary` and `GET /dashboard/payments-summary` accept `from_date` and `to_date` (`YYYY-MM-DD`).

Definitions:
- Open inquiries: current jobs in `NEW_INQUIRY`, `QUOTATION_PREPARED` or `AWAITING_CONFIRMATION`.
- Quotations awaiting confirmation: current jobs in `AWAITING_CONFIRMATION`.
- Open quotation pipeline value: sum of `quoted_amount` for current `QUOTATION_PREPARED` and `AWAITING_CONFIRMATION` jobs. Confirmed, lost and cancelled jobs are excluded.
- Follow-ups due today: non-lost, non-cancelled jobs whose `next_follow_up_at` falls on the shop-local current date.
- Follow-ups overdue: non-lost, non-cancelled jobs whose `next_follow_up_at` is before shop-local today.
- In production: current `CONFIRMED` jobs whose current stage is missing or is not the category's final stage. Cancelled jobs are not counted (`CANCELLED` is a lifecycle status; reopen is not implemented).
- Completed jobs in period: current `COMPLETED` jobs, or `CONFIRMED` jobs still on their category's final stage, whose latest history row onto the current stage falls in the requested period. There is no `completed_at` column.
- Inquiry-to-confirmation conversion: jobs **created** in the requested period that are currently `CONFIRMED` or `COMPLETED`, divided by jobs created in that period. The rate is a four-decimal decimal string. Jobs still open in the period remain in the denominator.
- Payments received: sum of `payments.amount` whose `paid_at` is in the requested period.
- Outstanding balance: sum of `final_amount - total paid` for current `CONFIRMED` and `COMPLETED` jobs.

Empty datasets return zeros and empty lists, not errors. Production status and payment status are independent.

## 8. HTTP behavior

Use consistent status codes:
- `200` successful read/update.
- `201` successful creation.
- `204` successful operation with no response body where appropriate.
- `400` malformed or invalid operation.
- `401` unauthenticated request.
- `403` authenticated but not authorized.
- `404` missing resource.
- `409` state/concurrency conflict.
- `422` schema validation error if consistent with FastAPI conventions.

Do not leak whether protected resources exist when that would violate the security policy.

## 9. API contract approval

Before implementing each module, verify its endpoints and schemas against this document and the database design. If an endpoint needs a business rule not specified in the requirements, ask before guessing. Update this contract when approved changes are made.

---

## 10. v2 surface

### 10.1 Rules that apply to every v2 endpoint

- **Every response is scoped to the caller's permissions.** The v1 habit of returning a full collection and letting the client filter is prohibited; it is error 3.2 in `docs/10`.
- **Everything that lists is paginated.** Default 50 per page, maximum 200. No endpoint returns an unbounded collection.
- Money is a decimal string in JSON, never a float. Phones are strings. Business dates are `YYYY-MM-DD`; timestamps are RFC 3339 with an offset.
- Permissions are checked per endpoint against the database, not against a token claim.
- Any request that writes also writes an `activity_log` row.
- Computed values — line amount, document total, balance, payment status — are server-derived. A client-supplied value is ignored, not trusted.

### 10.2 Documents

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `/documents` — filter by type, status, customer, date range, free text; paginated | `Sales Register` |
| `POST` | `/documents` — create a bill or quotation with its lines; allocates the number and, for a bill, creates one job per line in the same transaction | `New Bill` / `Quotation` |
| `GET` | `/documents/{id}` | `Sales Register` |
| `POST` | `/documents/{id}/revisions` — the only way to change an issued bill; requires a reason | `Edit Bill` |
| `POST` | `/documents/{id}/cancel` — reason and adjustment type | `OWNER` only |
| `POST` | `/documents/{id}/repeat` — seed a new document from an existing one | `New Bill` |
| `GET` | `/documents/{id}/pdf` — `variant=letterhead\|colour` | same as read |
| `GET` | `/documents/{id}/share-text` — the WhatsApp message body; the client opens `wa.me` itself | same as read |

`POST /documents` rejects a line whose dimensions and rate type disagree — a line with width and height on an area product must use `SQ_FT` or `SQ_IN`. That is error 3.12.

### 10.3 Production

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `/jobs` — filter by status, department, assigned user, due date, informed flag; paginated | `Pending Work` |
| `POST` | `/jobs/{id}/status` — target status, optional file location, notes, attributed user | `Update Jobs` |
| `POST` | `/jobs/{id}/route` — department, vendor, vendor due date | `Update Jobs` |
| `POST` | `/jobs/{id}/design-ready` — final design charge, file location, destination department, vendor, vendor due | `Update Jobs` |
| `POST` | `/jobs/{id}/direct-ready` — requires explicit `confirmed: true` | `Update Jobs` |
| `POST` | `/jobs/{id}/assign` | `Assign Jobs` |
| `POST` | `/jobs/{id}/informed` | `Pending Work` |
| `GET` | `/jobs/{id}/history` | `Pending Work` |

Every write here takes an optional `attributed_user_id` and always records the operator separately.

### 10.4 Payments

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `/payments` — paginated, filterable by date and mode. Also returns `amount_total` for the filtered set (not only the current page) | `Payments` |
| `POST` | `/payments` — positive amounts only | `Payments` |
| `GET` | `/payments/{id}/receipt-pdf` | `Payments` |
| `POST` | `/payment-adjustments` — refund or duplicate-entry reversal, linked to a payment and a cancellation | `OWNER` only |
| `GET` | `/documents/{id}/ledger` — receipts, adjustments, balance, derived payment status | `Payments` |

A negative payment amount is rejected. Refunds go through `/payment-adjustments`.

### 10.5 Enquiries

`GET /enquiries` (paginated, filter by status and follow-up date), `POST /enquiries`, `POST /enquiries/{id}/status`, `POST /enquiries/{id}/convert` returning the created document.

### 10.6 Pricing intelligence

`POST /pricing/history` — body is a line specification; returns up to 50 previous prices, each flagged `exact` or `reference`, sorted exact first then most recent. Only an `exact` match may be applied without retyping, which is the rule his build already enforces in the client and we enforce in the contract.

`GET /pricing/special-rates?customer_id=` and `POST /pricing/special-rates`.

### 10.7 Masters and settings

`departments`, `vendors`, `products`, `traders`, `trader-rates`, `settings` — standard list, create, update and deactivate. All owner-only except product quick-add, which requires `New Bill`. Masters are editable in the application; no endpoint tells the user to go and edit a spreadsheet.

### 10.8 Users and permissions

`GET /users` (owner), `POST /users` (owner), `PATCH /users/{id}` (owner), `POST /users/{id}/reset-password` (owner), `POST /users/{id}/force-logout` (owner), `DELETE /users/{id}` with a job-reassignment target (owner), `POST /me/change-password` (any authenticated user), `GET /users/attribution-options` (any authenticated user, returns id and display name only).

### 10.9 Dashboard and reports

`GET /dashboard/summary` — the six tiles, the department donut, the 7-day series, the 12-month series, the call-pending and in-progress lists. One request, all figures server-computed with `Asia/Kolkata` day boundaries.

`GET /reports/monthly`, `/reports/collections-by-mode` (gross and net shown separately), `/reports/outstanding-ageing`, `/reports/top-customers`, `/reports/inactive-customers`, `/reports/cancellations`, `/reports/staff-activity`.

### 10.10 Expenses, purchases, traders, costing

`expenses`, `purchases`, `purchase-rates`, `trader-work` with standard list and create. `POST /costing/estimate` and `POST /costing/sheet-layout` are stateless calculators.

`GET/POST /rate-book`, `PATCH/DELETE /rate-book/{id}` — isolated in-house and outsource price diary. `GET` requires `book=INHOUSE|OUTSOURCE`. Optional `q` searches product, description, supplier and quantity. Same `Purchases` permission. Rows must not appear on purchases, bills, payments, dashboard or reports. Purchase and selling amounts are totals for the listed quantity.

### 10.11 Database backups (production host)

Backup records are stored in S3 and on a Docker volume. They are not stored in the CRM PostgreSQL database.

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/backups` — summary tiles plus paginated history | `OWNER` only |
| `GET` | `/backups/{id}` — one record including error text | `OWNER` only |
| `GET` | `/backups/{id}/download` — short-lived S3 pre-signed URL | `OWNER` only |
| `POST` | `/backups/local` — fresh PostgreSQL custom-format attachment, audited as `downloadBackup` | Owner access, including legacy `ADMIN` |
| `GET` | `/api/v2/backup-status/public` — public summary, no S3 keys or credentials | `X-Backup-Status-Token` |
| `GET`/`POST` | `/backup-status` — HTML status page | backup status token cookie |

Download never returns a permanent S3 URL or AWS credentials. The HTML page is `noindex` and rate-limited.
The local export uses the active API database and requires PostgreSQL client tools. It returns 409 for an overlapping export and 503 if creation or verification fails. It does not add a scheduled S3 history entry.

### 10.12 Vyapari khata (isolated trade book)

Large vyapari accounts live only in this book. `khata_parties` and `khata_entries` are not customers, bills, jobs or receipts. Khata rows must not appear on Sales Register, Payments, production or Customer Search. Regular bills keep a single outstanding on `documents`/`receipts`.

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `/khata/parties?q=&date_from=&date_to=&sort=` — list active vyapari with `total_work`, `total_received`, `outstanding`; also `outstanding_total` and `received_total` for the full filtered set (all pages); `q` optional; `sort` is `outstanding` (default), `name`, `received` or `work` | `Customer Search` / `Sales Register` / `Payments` |
| `POST` | `/khata/parties` — create a vyapari; same name and 10-digit mobile rules as customers | `Customer Search` / `New Bill` |
| `PATCH` | `/khata/parties/{id}` — name, phone, address, business_name | `Customer Search` / `Sales Register` / `Payments` |
| `GET` | `/khata/parties/{id}?date_from&date_to` — opening, period work/received, closing, running-balance rows | same as search |
| `GET` | `/khata/parties/{id}/share-text` — WhatsApp body; PDF is the print page | same as search |
| `POST` | `/khata/parties/{id}/entries` — `kind=JOB` (udhari) or `kind=PAYMENT` (jama) | jobs: `New Bill`; payments: `Payments` |
| `PATCH` | `/khata/entries/{id}` — edit a job entry only | `Edit Bill` / `New Bill` |

Print/share uses `/print/khata/{id}` and the same html2pdf + `navigator.share` path as bills and receipts. Overpayment is rejected (`409`). Regular customer create/patch stay on `/customers`.
