# Madweb CRM — Development Roadmap

**Version:** 2.0  
**Purpose:** Sequential implementation with acceptance gates

> Phases 0–8 below are the v1 build and are complete. The v2 work — reaching parity with the shop's own Google Sheets ERP — runs as Phases A–L at the end of this document.

## Phase 0 — Documentation and repository inspection

Tasks:
- Read `AGENTS.md` and all documents in `docs/`.
- Inspect the existing repository before changing anything.
- Identify existing code, tools and constraints.
- Resolve document conflicts and material open decisions.

Acceptance:
- Repository state and first incomplete phase are reported.
- No code is changed before requirements and architecture are understood.

## Phase 1 — Docker/backend foundation

Tasks:
- FastAPI app.
- Configuration and environment variables.
- PostgreSQL Docker service and persistent volume.
- SQLAlchemy session management.
- Health and database readiness endpoints.
- Alembic setup.
- Dependency management and `.env.example`.
- Initial tests.

Acceptance:
- API and PostgreSQL start with Docker Compose.
- Database persists across restarts.
- Health endpoints work.
- Secrets are not committed.
- No CRM business endpoints are added prematurely.

## Phase 2 — Schema and migrations

Tasks:
- Implement the seven core tables from the approved database design.
- Add foreign keys, constraints and indexes.
- Generate and review Alembic migration.
- Test migration on an empty database.
- Test migration against representative data in a disposable database.

Acceptance:
- Schema matches the approved design.
- Migrations apply cleanly.
- Existing data is not reset or destroyed.

## Phase 3 — Authentication, sessions and RBAC

Tasks:
- Implement the approved session/authentication design.
- Secure initial Admin provisioning.
- Implement Admin and Staff roles.
- Implement Admin-only staff creation.
- Implement active-user attribution options.
- Add authorization tests.

Acceptance:
- Role permissions match requirements.
- Attribution dropdown is not used for authentication/authorization.
- Shared-system workflow and Admin-only staff creation are reconciled securely.

## Phase 4 — Customers, categories and workflows

Tasks:
- Customer CRUD/search.
- Category CRUD/deactivation.
- Stage configuration, ordering and activation/deactivation.
- Validate initial/final stage configuration.
- Add tests.

Acceptance:
- Customers support multiple jobs.
- Categories and stages are dynamic.
- Historical references are preserved.
- No category-specific hardcoded workflow is required.

## Phase 5 — Jobs, quotations and status history

Tasks:
- Inquiry creation and search.
- Quotation preparation and updates.
- Lifecycle transitions.
- Confirmation of existing job.
- Production-stage update.
- Attribution and append-only history.
- Filtering, sorting and pagination.
- Concurrency protection.
- Add tests.

Acceptance:
- Confirmation does not duplicate jobs.
- Category workflow is enforced.
- History is correct and atomic.
- Invalid transitions are rejected.
- Selected attribution person is recorded.

## Phase 6 — Payments and dashboard

Tasks:
- Payment creation and history.
- Derived paid amount, balance and payment status.
- Dashboard aggregations.
- Date/timezone definitions.
- Tests.

Acceptance:
- Partial payments and balances are correct.
- Production and payment statuses remain independent.
- Dashboard values are derived from database data.
- Unresolved refund/overpayment policy is not guessed.

## Phase 7 — Backend integration and acceptance

Tasks:
- Run full test suite.
- Verify migrations, permissions, lifecycle, workflows, history, payments and dashboard.
- Verify Docker startup and data persistence.
- Review API documentation and setup instructions.
- Create `docs/07-backend-acceptance-report.md`.

Acceptance:
- Every critical criterion in the business requirements passes.
- Failures are fixed before declaring the backend complete.
- Deviations and unresolved issues are documented.
- No frontend implementation has started.

## Phase 8 — Frontend

The Next.js application in `web/` consumes the documented FastAPI contract. Do not change backend schemas, migrations, or business rules for frontend convenience.

---

## v2 — Sheets ERP parity

Full analysis in `docs/10-gsheet-erp-parity-plan.md`; visual specification in `docs/11-ui-design-spec.md`. Backend and database first, as before. Each phase ends with migrations applied, tests green, and a written report of files changed, commands run and actual results.

| Phase | Scope | Gate |
| --- | --- | --- |
| **A** | Update `docs/01`, `03`, `04`, `05`, `06` and add `docs/11`. No code | Documents agree with the eight decisions and with each other |
| **B** | Document layer: `documents`, `document_items`, revisions, cancellations, `number_sequences`. Amount and area computation in a tested service. Immutable issued bills | A bill with mixed `PIECE` and `SQ_FT` lines totals exactly as the real MAD013 does. Numbering survives concurrent saves |
| **C** | Production rework: one job per line created in the same transaction, configurable departments, vendors, the status machine, routing, direct-ready, design-ready, assignment, informed flag. Dual attribution in history | Every transition in `docs/01` §8.1 is allowed, every other one rejected. No bill can exist without its jobs |
| **D** | Five roles, fourteen permissions, server-side enforcement per endpoint, staff lifecycle, force-logout, password change | Each permission gated both ways. No response carries records the caller cannot see |
| **E** | Payments against documents, positive-only, `payment_adjustments` for refunds, cancellation with adjustment type, outstanding and ageing | Gross and net collections differ correctly on the four real refund rows. No adjustment reason appears as a payment mode |
| **F** | Enquiries with seven statuses, follow-up dates, conversion to a document | An enquiry converts without re-keying and keeps its link |
| **G** | Previous-price search with exact-versus-reference ranking, products as records, special rates applied on the form | An exact spec match is one click; a near match cannot be applied silently |
| **H** | Server-rendered A5 invoice, quotation, job card and receipt in letterhead and colour variants; WhatsApp share text | Multi-page bills paginate server-side. No pop-up dependency, no disabled print button |
| **I** | Dashboard and reports parity, all figures derived | Every figure traceable to a query. Nothing hardcoded |
| **J** | UI parity per `docs/11`: shell, palette, tiles, tables, job cards, breakpoints, date pickers | Side-by-side against his app at 1440, 1100, 800 and 420 px |
| **K** | Idempotent, re-runnable import of the live sheet; parallel run; reconciliation report on every run | Bill count, sales, collections and outstanding match the sheet exactly. Cutover only after a clean run the owner reviewed |
| **L** | Expenses, purchases, purchase rates, traders and the unbilled ledger, credit limits, discount approvals enforced in the save path, costing tools | Each module is reachable from the screen where the work happens, not from a generic form |

### Standing constraints for v2

- Never return an unbounded collection, and never filter for permissions in the browser.
- Money is `NUMERIC`, phones are text, business dates are `DATE`, event times are `TIMESTAMPTZ`, and day boundaries resolve through one shared `Asia/Kolkata` helper.
- No tax logic (decision C8), no customer portal (C6), no automated messaging (C7).
- The 19 defects in `docs/10` section 3 are regression tests, not notes. Each phase closes the ones in its scope and leaves a test behind.

## Working protocol

- Implement one phase at a time.
- At the end of a phase, report files changed, commands run, actual test results, known issues and the next phase.
- Do not proceed past failed acceptance criteria.
- Stop for approval when a material business or schema decision is unresolved.
- Keep changes focused and avoid unrelated refactors.
