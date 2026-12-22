# Madweb CRM — Database Design

**Version:** 2.0  
**Status:** Sections 1–16 describe the shipped v1 schema. Section 17 defines the v2 additions approved in `docs/10-gsheet-erp-parity-plan.md` section 0.

## 1. Design principles

- PostgreSQL with UUID primary keys.
- Seven core tables: `users`, `customers`, `print_categories`, `workflow_stages`, `jobs`, `payments`, `job_status_history`.
- Do not create a table for each printing category or each status.
- Use Alembic migrations.
- Use NUMERIC for money and timezone-aware timestamps.
- Prefer deactivation over deleting records referenced by jobs or history.
- Exact field lengths/defaults may be adjusted for implementation quality, but business semantics and relationships require approval to change.



## 2. `users`

Purpose: owner/Admin and staff directory, role and active status.

Proposed columns:

- `id UUID PRIMARY KEY`
- `display_name VARCHAR(150) NOT NULL`
- `username VARCHAR(100) NOT NULL UNIQUE`
- `password_hash VARCHAR(...) NOT NULL`
- `role VARCHAR(20) NOT NULL CHECK (role IN ('ADMIN', 'STAFF'))`
- `is_active BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at TIMESTAMPTZ NOT NULL`
- `updated_at TIMESTAMPTZ NOT NULL`

Do not store plaintext passwords. Do not expose `password_hash` in API responses. A secure initial Admin must be provisioned through a documented process. Do not hardcode credentials.

The dropdown displays active users. User deactivation must not delete their historical attribution.

## 3. `customers`

Proposed columns:

- `id UUID PRIMARY KEY`
- `name VARCHAR(200) NOT NULL`
- `phone VARCHAR(40) NOT NULL`
- `business_name VARCHAR(200) NULL`
- `address TEXT NULL`
- `notes TEXT NULL`
- `is_active BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at TIMESTAMPTZ NOT NULL`
- `updated_at TIMESTAMPTZ NOT NULL`

Phone is text, not numeric. Do not require phone to be globally unique unless the business explicitly approves it; family/business contacts may share a number. Index normalized/searchable phone and name as appropriate. One customer may have many jobs.

## 4. `print_categories`

Proposed columns:

- `id UUID PRIMARY KEY`
- `name VARCHAR(120) NOT NULL`
- `description TEXT NULL`
- `is_active BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at TIMESTAMPTZ NOT NULL`
- `updated_at TIMESTAMPTZ NOT NULL`

Avoid duplicate active category names using an appropriate uniqueness rule. Deactivated categories referenced by jobs must remain available to historical records.

## 5. `workflow_stages`

Proposed columns:

- `id UUID PRIMARY KEY`
- `category_id UUID NOT NULL REFERENCES print_categories(id)`
- `name VARCHAR(120) NOT NULL`
- `sequence INTEGER NOT NULL CHECK (sequence > 0)`
- `is_initial BOOLEAN NOT NULL DEFAULT FALSE`
- `is_final BOOLEAN NOT NULL DEFAULT FALSE`
- `is_active BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at TIMESTAMPTZ NOT NULL`
- `updated_at TIMESTAMPTZ NOT NULL`

Require a unique sequence per category and prevent duplicate stage names within a category where appropriate. The application must validate that each active workflow has exactly one active initial stage and one active final stage. Cross-row rules may need application/service validation or a carefully designed database mechanism.

A referenced stage must not be hard-deleted. Deactivate it instead. Reordering must avoid sequence collisions during updates.

## 6. `jobs`

Proposed columns:

- `id UUID PRIMARY KEY`
- `job_number VARCHAR(40) NOT NULL UNIQUE`
- `customer_id UUID NOT NULL REFERENCES customers(id)`
- `category_id UUID NOT NULL REFERENCES print_categories(id)`
- `title VARCHAR(200) NOT NULL`
- `description TEXT NOT NULL`
- `quantity INTEGER NOT NULL CHECK (quantity > 0)`
- `specifications JSONB NOT NULL DEFAULT '{}'`
- `lead_status VARCHAR(32) NOT NULL`
- `current_stage_id UUID NULL REFERENCES workflow_stages(id)`
- `quoted_amount NUMERIC(12,2) NULL CHECK (quoted_amount >= 0)`
- `final_amount NUMERIC(12,2) NULL CHECK (final_amount >= 0)`
- `advance_amount NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (advance_amount >= 0)`
- `due_date TIMESTAMPTZ NULL`
- `next_follow_up_at TIMESTAMPTZ NULL`
- `notes TEXT NULL`
- `created_at TIMESTAMPTZ NOT NULL`
- `updated_at TIMESTAMPTZ NOT NULL`

The proposed lifecycle values are:
`NEW_INQUIRY`, `QUOTATION_PREPARED`, `AWAITING_CONFIRMATION`, `CONFIRMED`, `COMPLETED`, `LOST`, `CANCELLED`.

The API/service layer must enforce allowed transitions. A confirmed job must have a valid initial/current production stage according to the approved transition policy. A job's `current_stage_id` must reference a stage belonging to its `category_id`; enforce this at service level and use stronger database constraints if practical.

`specifications` holds category-specific JSON fields such as dimensions, material, finish, colors, sides and mounting details. Common fields remain regular columns.

Clarify whether a job number is sequential/human-readable or generated with a safe unique scheme. Do not use a race-prone `MAX(job_number) + 1` implementation.

## 7. `payments`

Proposed columns:

- `id UUID PRIMARY KEY`
- `job_id UUID NOT NULL REFERENCES jobs(id)`
- `amount NUMERIC(12,2) NOT NULL CHECK (amount > 0)`
- `payment_method VARCHAR(40) NOT NULL`
- `reference_number VARCHAR(160) NULL`
- `paid_at TIMESTAMPTZ NOT NULL`
- `notes TEXT NULL`
- `created_at TIMESTAMPTZ NOT NULL`

Payment methods should support at least cash, UPI and bank transfer; decide whether values are an enum or validated strings based on the API contract. Multiple payments per job are expected.

Total paid is the sum of valid payment records. Outstanding balance is `final_amount - total_paid`. Payment status is derived:

- `UNPAID` when total paid is zero.
- `PARTIALLY_PAID` when total paid is greater than zero and less than the amount due.
- `PAID` when total paid equals the amount due.

Before implementing overpayment, refunds, voiding or payment corrections, ask for policy decisions. Do not silently permit negative outstanding balances or mutate payment history without an approved correction model.

## 8. `job_status_history`

Proposed columns:

- `id UUID PRIMARY KEY`
- `job_id UUID NOT NULL REFERENCES jobs(id)`
- `from_stage_id UUID NULL REFERENCES workflow_stages(id)`
- `to_stage_id UUID NOT NULL REFERENCES workflow_stages(id)`
- `updated_by_user_id UUID NOT NULL REFERENCES users(id)`
- `notes TEXT NULL`
- `created_at TIMESTAMPTZ NOT NULL`

The `updated_by_user_id` is the selected attribution person, not necessarily the authenticated operator. Validate that the selected user exists and is active when the update is made. Preserve this reference if that user is later deactivated.

The first production-stage assignment may have a null `from_stage_id`. History is append-only for normal operations. Current-stage update and history insert must happen in one transaction.

## 9. Relationships

- `customers 1 ── many jobs`
- `print_categories 1 ── many jobs`
- `print_categories 1 ── many workflow_stages`
- `workflow_stages 1 ── many jobs` through current stage
- `jobs 1 ── many payments`
- `jobs 1 ── many job_status_history`
- `users 1 ── many job_status_history` through selected attribution user



## 10. Indexes

At minimum, evaluate indexes for:

- Foreign keys and commonly joined identifiers.
- `jobs.job_number` (unique).
- `jobs.customer_id`, `jobs.category_id`, `jobs.lead_status`, `jobs.current_stage_id`.
- `jobs.next_follow_up_at`, `jobs.due_date`, `jobs.created_at`.
- `workflow_stages(category_id, sequence)`.
- `payments(job_id, paid_at)`.
- `job_status_history(job_id, created_at)`.
- Customer name/phone search, using appropriate PostgreSQL indexing for the chosen search behavior.

Avoid adding indexes without considering query patterns and write costs.

## 11. Deletion and history policy

- Prefer `is_active = false` for users, categories and workflow stages that have historical references.
- Do not cascade-delete payment or status history when a job is deleted.
- Jobs with history or payments should normally be cancelled/archived rather than hard-deleted.
- Define deletion restrictions and return clear API errors.
- Stage deactivation must not break historical displays. For jobs currently on a deactivated stage, do not silently rewrite history; require a deliberate valid transition or a documented migration of current state.



## 12. Transaction and concurrency requirements

- Update job stage and insert history atomically.
- Use row locking or optimistic concurrency/version checks to prevent simultaneous updates silently overwriting each other.
- Validate category/stage compatibility inside the transaction.
- Payment creation must not be double-counted on retries. Add idempotency only with a documented API design.
- Generate job numbers without race conditions.



## 13. Mermaid ER diagram

```mermaid
erDiagram
    CUSTOMERS ||--o{ JOBS : has
    PRINT_CATEGORIES ||--o{ JOBS : classifies
    PRINT_CATEGORIES ||--|{ WORKFLOW_STAGES : configures
    WORKFLOW_STAGES o|--o{ JOBS : current_stage
    JOBS ||--o{ PAYMENTS : receives
    JOBS ||--o{ JOB_STATUS_HISTORY : records
    USERS ||--o{ JOB_STATUS_HISTORY : attributed_to
```





## 14. Migration plan

1. Create the initial migration for all seven core tables and indexes.
2. Review generated migration SQL before applying it.
3. Test migration from an empty database.
4. Test upgrade against a disposable database containing representative records.
5. Never edit an applied migration; create a new migration for later changes.
6. Never automatically reset a developer's or production database.



## 15. Decisions requiring confirmation before affected code

Ask for clarification if not specified elsewhere:

- Authentication/session design for the shared system and Admin-only staff creation.
- Job number format.
- Whether final amount can change after payments exist and how corrections are audited.
- Overpayment/refund/void policy.
- Exact rules when a workflow stage is deactivated while jobs reference it.
- Whether jobs can be reopened after `LOST`, `CANCELLED` or `CONFIRMED`.



## 16. Phase 2 implementation notes

These notes record how the approved schema is enforced. They do not change business rules.

### Database-level enforcement

- Foreign keys use `ON DELETE RESTRICT` so users, categories, stages, jobs, payments and history cannot be removed in a way that silently destroys related records.
- Payments and job status history are not cascade-deleted.
- Active print category names are unique (`uq_print_categories_active_name`).
- Active stage names are unique per category.
- Stage sequence is unique per category. The constraint is deferrable so reordering can be done in one transaction without collisions.
- At most one active initial stage and one active final stage per category are enforced with partial unique indexes.
- A job's `current_stage_id`, when set, must belong to the job's `category_id` via composite foreign key `fk_jobs_current_stage_same_category`.
- Check constraints enforce user roles, lead statuses, positive quantity/sequence/payment amount, and non-negative money columns.
- `password_hash` is `VARCHAR(255)`.
- Payment methods are stored as `VARCHAR(40)` rather than a closed database enum, so additional configured methods do not require a schema change.



### Service-layer enforcement (later phases)

The following cannot be fully enforced by this schema and must be validated by the service layer:

- Each active workflow must have **exactly** one active initial stage and one active final stage (the database enforces at most one).
- The selected attribution user must exist and be **active** at the time of a stage change. History keeps the user ID if that user is later deactivated.
- Job stage updates and history inserts must commit or roll back together.
- Attribution identity must not be used for authorization.
- Allowed inquiry lifecycle transitions.
- Job-number generation without `MAX(job_number) + 1`. Phase 5 generates `MW-YYYYMMDD-XXXXXXXX`.
- Concurrent stage updates (expected current stage or equivalent). A version column was not added because it is not in the approved schema. Phase 5 uses optional `expected_current_stage_id`.
- Payment-method allow-list, overpayment/refund policy, and idempotency. Phase 6 allows `CASH`, `UPI` and `BANK_TRANSFER`, rejects overpayment with `409`, and does not implement refunds, voids or idempotency keys.

---

## 17. v2 schema — document layer and production rework

Approved by decisions C1 to C8 in `docs/10-gsheet-erp-parity-plan.md` section 0. Everything here is additive except where marked retired. No applied migration is edited; each change ships as a new migration.

### 17.1 Numbering

`number_sequences` — `scope VARCHAR` (`BILL`, `QUOTATION`, `RECEIPT`, `ENQUIRY`), `prefix VARCHAR`, `next_value BIGINT`. Allocation happens inside the caller's transaction using `SELECT ... FOR UPDATE` on the scope row. Never `MAX(...) + 1` over the business table. Seeded from the shop's current counters so imported numbers continue rather than restart.

### 17.2 Documents

`documents`
- `id UUID PK`, `number VARCHAR(40) NOT NULL UNIQUE`
- `doc_type VARCHAR(16) NOT NULL CHECK (doc_type IN ('BILL','QUOTATION'))`
- `status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','CANCELLED'))`
- `customer_id UUID NOT NULL REFERENCES customers(id)`
- `customer_address TEXT NULL` — captured at issue time, not a live join
- `doc_date DATE NOT NULL`, `delivery_date DATE NULL`
- `total NUMERIC(12,2) NOT NULL DEFAULT 0`
- `created_by_user_id UUID NOT NULL REFERENCES users(id)`
- `attributed_user_id UUID NOT NULL REFERENCES users(id)`
- `created_at`, `updated_at TIMESTAMPTZ NOT NULL`

`document_items`
- `id UUID PK`, `document_id UUID NOT NULL REFERENCES documents(id)`, `position INTEGER NOT NULL`
- `description VARCHAR(300) NOT NULL`, `product_id UUID NULL REFERENCES products(id)`
- `size_text VARCHAR(120) NULL`, `width NUMERIC(10,3) NULL`, `height NUMERIC(10,3) NULL`
- `unit VARCHAR(8) NOT NULL CHECK (unit IN ('mm','cm','inch','ft'))`
- `rate_type VARCHAR(8) NOT NULL CHECK (rate_type IN ('PIECE','SQ_FT','SQ_IN','JOB'))`
- `quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0)`
- `rate NUMERIC(12,4) NOT NULL CHECK (rate >= 0)`
- `discount NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (discount >= 0)`
- `design_charge NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (design_charge >= 0)`
- `material VARCHAR(200) NULL`, `finish VARCHAR(200) NULL`
- `target_department_id UUID NULL REFERENCES departments(id)`
- `amount NUMERIC(12,2) NOT NULL CHECK (amount >= 0)`
- `UNIQUE (document_id, position)`

`amount` is persisted but always written by the service from `max(0, quantity × rate × area − discount)`. Never accept a client-supplied amount. `rate` keeps four decimal places because real data contains rates such as `13.87` and `2.33`.

Design charge is a column on the line. It is **not** injected as an extra line item, which is error 3.9 in `docs/10`. The document total is the sum of `amount + design_charge` across lines.

**Tax.** No tax columns are created (decision C8). The line and document tables are shaped so `tax_rate` and `tax_amount` can be added later without moving data, but no tax logic exists.

### 17.3 Revisions and cancellations

`document_revisions` — `id`, `document_id`, `reason TEXT NOT NULL`, `before_state JSONB NOT NULL`, `after_state JSONB NOT NULL`, `old_total NUMERIC(12,2)`, `new_total NUMERIC(12,2)`, `created_by_user_id`, `created_at`.

`document_cancellations` — `id`, `document_id UNIQUE`, `reason TEXT NOT NULL`, `adjustment_type VARCHAR(40) NOT NULL`, `reversed_amount NUMERIC(12,2) NOT NULL`, `created_by_user_id`, `created_at`.

### 17.4 Production

`departments` — `id`, `name VARCHAR(80)`, `kind VARCHAR(24) CHECK (kind IN ('DESIGN','IN_HOUSE','OUTSOURCE','DIRECT_DELIVERY'))`, `sequence INTEGER`, `is_active BOOLEAN`. Seeded with Designing, Digital Printing, Flex & Vinyl, Outsource, Direct Delivery. `kind` drives which status path applies, so a new department does not need code changes.

`vendors` — `id`, `name VARCHAR(160)`, `phone VARCHAR(40) NULL`, `is_active BOOLEAN`. One vendor list, replacing his three.

`user_departments` — `user_id`, `department_id NULL` where null means all departments.

`jobs` is reshaped: add `document_id`, `document_item_id UNIQUE`, `department_id`, `production_status VARCHAR(24)`, `assigned_user_id NULL`, `vendor_id NULL`, `vendor_due_date DATE NULL`, `file_location TEXT NULL`, `final_design_charge NUMERIC(12,2)`, `customer_informed_at TIMESTAMPTZ NULL`. `current_stage_id`, `category_id`, `quoted_amount` and `final_amount` are retired after migration.

`production_status` values: `DESIGN_PENDING`, `DESIGNING`, `APPROVAL_PENDING`, `APPROVED`, `QUEUED`, `PRINTING`, `FINISHING`, `FILE_SENT`, `IN_PRODUCTION`, `DISPATCHED`, `RECEIVED`, `READY`, `DELIVERED`. Allowed transitions live in the service layer and are tested, per `docs/01` section 8.1.

`workflow_stages` is **retired**. Its rows are migrated into the status machine; the table is not dropped until the migration is verified against production data.

`job_status_history` gains `from_status`, `to_status`, `from_department_id`, `to_department_id`, `operator_user_id` and `detail JSONB`. The existing `updated_by_user_id` becomes the attributed person. Both are `NOT NULL` going forward; backfill sets the operator equal to the attributed person for historical rows.

### 17.5 Payments

`payments` gains `document_id` and keeps positive-only amounts. Refunds move out of the payments table into:

`payment_adjustments` — `id`, `payment_id NULL REFERENCES payments(id)`, `document_id NOT NULL`, `amount NUMERIC(12,2) NOT NULL CHECK (amount > 0)`, `kind VARCHAR(40) NOT NULL` (`REFUND`, `DUPLICATE_ENTRY`), `reason TEXT`, `cancellation_id NULL`, `created_by_user_id`, `created_at`.

This is the fix for error 3.4. Gross collections sum `payments`; net collections subtract `payment_adjustments`. The payment-mode report never shows an adjustment reason as a payment mode again.

### 17.6 Masters, enquiries and the rest

- `products` — `id`, `name UNIQUE`, `default_rate NUMERIC(12,4)`, `default_rate_type`, `is_active`.
- `enquiries` — customer fields, `product_id NULL`, specification, quantity, committed rate, `status VARCHAR(24)`, follow-up date, note, `converted_document_id NULL`, operator and attributed user.
- `customer_special_rates` — `customer_id`, spec key columns, `rate`, `updated_at`. Applied automatically on the billing form, not looked up by hand.
- `customer_credit_limits` — `customer_id UNIQUE`, `limit_amount`. Checked on save; warn or block per configuration.
- `discount_approvals` — request payload, requester, `status`, decider, decided_at. The document save path must consult this; an unenforced approval table is error 3.10.
- `expenses`, `purchases`, `purchase_rates` — as in his sheet, with `supplier` replaced by `vendor_id`.
- `traders`, `trader_rates`, `trader_work` — trader ledger with `status` in `UNBILLED`, `RATE_PENDING`, `BILLED`.
- `activity_log` — `id`, `created_at`, `user_id`, `role`, `action VARCHAR(64)`, `reference VARCHAR(80)`, `detail JSONB`. Append-only.
- `settings` — key/value, editable in the application. Replaces "go and edit the Google Sheet".
- `khata_parties` — isolated vyapari accounts (`name`, `phone`, `business_name`, `address`, `is_active`). Not `customers`.
- `khata_entries` — `kind` `JOB` (udhari) or `PAYMENT` (jama), `entry_date`, `name`, `description`, `quantity`, `rate`, `amount`, `mode`. Not bills, production jobs or receipts.
- `rate_book_entries` — isolated in-house / outsource price diary (`book` `INHOUSE` or `OUTSOURCE`, product, description, supplier, quantity, purchase_rate, selling_rate, rate_date, soft-delete). Not purchases, bills, stock or reports.

### 17.7 Indexes and constraints

Add indexes on `documents(customer_id)`, `documents(doc_date)`, `documents(status, doc_type)`, `document_items(document_id, position)`, `jobs(production_status)`, `jobs(department_id)`, `jobs(assigned_user_id)`, `jobs(document_id)`, `payments(document_id, paid_at)`, `activity_log(created_at)`, `enquiries(status, follow_up_date)`, `khata_parties(name)`, `khata_parties(phone)`, `khata_entries(party_id, entry_date)`, `rate_book_entries(book, rate_date)` for live rows.

All money stays `NUMERIC`. All phone columns stay text. Business dates are `DATE`; event timestamps are `TIMESTAMPTZ`, with day boundaries resolved in `Asia/Kolkata` in one shared helper. These three rules exist because his version broke all three (errors 3.3 and 3.7).

### 17.8 Migration sequence

1. Masters and numbering: `departments`, `vendors`, `products`, `settings`, `number_sequences`.
2. Document layer: `documents`, `document_items`, `document_revisions`, `document_cancellations`.
3. Production: reshape `jobs`, extend `job_status_history`, add `user_departments`.
4. Payments: add `document_id`, add `payment_adjustments`.
5. Roles: extend `users`, add `permissions` storage.
6. Remaining modules from 17.6.
7. Retire `workflow_stages` and the obsolete `jobs` columns, only after the import in Phase K reconciles.

