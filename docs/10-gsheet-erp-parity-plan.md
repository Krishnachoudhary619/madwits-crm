# MadWits Sheets ERP — Parity Analysis and Migration Plan

**Version:** 0.3 (approved in principle)
**Status:** All business decisions taken (section 0). Phase A may start. Only the Apps Script project ID is outstanding (section 7)
**Source analysed:** `MadWits ERP V7.0 Core Preview` Apps Script web app and its backing spreadsheet (`1vSu694LZqd2oEs8r4qZWshooY0-MXGSJhWwB8Bqely8`), exported 06 Dec 2026.

Local working copies (git-ignored, contain real customer data):

| File | Contents |
| --- | --- |
| `reference/gsheet/madwits.xlsx` | Full spreadsheet export, 30 tabs |
| `reference/gsheet/dump.txt` | Tab names, headers and sample rows |
| `reference/gsheet/client_app.js` | Decoded client application, 2052 formatted lines |
| `reference/gsheet/client_markup.html`, `style0.css`, `style1.css` | Shell markup and the two stylesheets |

The Apps Script server file (`Code.gs`) was not obtainable from the published web app. Everything in section 1 below is derived from the client code and from the real data in the sheet. Server-only rules — numbering locks, permission re-checks, the `productHistory` ranking, and the `advanced` action handlers — are marked as **unverified** where they matter.

---

## 0. Decisions taken

Recorded 06 Dec 2026. These override the corresponding rows in `docs/01` and `docs/05`; those documents are updated in Phase A.

| # | Decision | Effect |
| --- | --- | --- |
| C1 | **Adopt the document layer.** Add `documents` and `document_items`. `jobs` becomes a per-line production record | Material schema change. Drives Phases B and C |
| C2 | **Adopt his 5 roles and 15-permission matrix**, enforced server-side on every endpoint | Replaces the `ADMIN`/`STAFF` model in `docs/05` |
| C3 | **Record both identities.** Every attributable action stores the authenticated operator *and* the attributed person | Keeps the `docs/01` §3 attribution dropdown and adds his per-job assignment. The attributed person still grants no authorisation |
| C4 | **Adopt his status machine, but make the department list configurable** rather than hardcoded to the five he has today | Production has two axes: a fixed status machine and a department record the owner can add to. Replaces per-category configurable stages |
| C5 | **Full parity — build everything**, including the modules that are empty in his sheet today: expenses, purchases, traders and trader rates, credit limits, special rates, artwork, outsource costs, discount approvals, purchase rates, costing tools | Section 4 below is therefore a *deduplication* list, not a removal list. Features stay; duplicate storage for the same fact does not |
| C6 | **No customer portal.** `PortalLinks` is not built | Removes tokenised public links and their expiry/revocation handling |
| C7 | **WhatsApp stays a `wa.me` deep link**, as in his build. No automated sending | Keeps us inside `docs/01` §13. The share action produces the PDF and the pre-filled text together |
| C8 | **No tax model.** "All prices are exclusive of GST" remains a printed note only | See the risk note below |
| — | **Parallel run.** Both systems run side by side for an agreed period, with repeatable imports, before cutover | Phase K must be re-runnable and must reconcile totals against the sheet on every run, not once |
| — | **Vyapari Khata is a private ledger.** Large trade accounts live in `khata_parties` / `khata_entries` and must not appear on Sales Register, Payments, production or regular customer bills. Regular bills keep a single outstanding. | Shop request 21 Dec 2026. Overrides the earlier “khata is a view over bills” approach in `docs/04` §10.12 |

**Risk accepted on C8.** Tax is not a field we can add cheaply later: rate and amount belong on the line, the document total is derived from them, and every stored total and every printed invoice would have to be recomputed and reissued. If GST registration ever becomes necessary, the document layer is rebuilt and historical invoices stay untaxed. Phase B will leave the line and document tables shaped so a tax column can be added without moving existing data, but no tax logic, no GSTIN and no tax display will be built.

Consequence of C5 for section 4: nothing in that table is dropped on scope grounds. What is still dropped is **duplication** — one production record instead of two, one vendor list instead of three, one product rate source instead of two, one terms setting instead of two. A feature that exists twice is built once.

---

## 1. What the customer actually built

### 1.1 Shape of the system

It is not a CRM. It is a small print-shop ERP whose central document is a **bill (invoice)** with multiple line items, and whose production unit is **one job per bill line**. Customers, enquiries, quotations, payments, production routing and vendor outsourcing all hang off that spine.

```
Customer ──< Bill (MAD###) ──< Bill line item (JSON)
                 │                    │
                 │                    └──> V7 Job (JOB7-MAD###-n)  ──> Department ──> Vendor
                 ├──< Payment (REC###)
                 └──< Cancellation / revision log

Customer ──< Quotation (QT###) ──< line item (JSON)
Customer ──< Enquiry (V7Enquiries)
```

### 1.2 Screens

Eighteen navigation entries, filtered per user:

| Screen | What it does |
| --- | --- |
| V7 Workspace | The real production console. Sub-tabs: Search, Production, Ready Jobs, Call Pending, Delivered, Enquiries, Import Orders, Trader Work, Setup |
| Dashboard | Six coloured KPI tiles, live job donut by department, 7-day sales bars, 12-month sales chart, pending jobs and customer-call list, collapsible legacy counters |
| New Bill | Multi-line billing form with live totals, customer autocomplete, advance capture |
| Quotation | Same form in quotation mode, plus previous-price lookup per line |
| Customer Search | Customer and item price history across all past bills |
| Sales Register | Filter by text/date/status, 50 per page, reprint, WhatsApp, edit, repeat, cancel |
| Pending Work | Legacy single-job-per-bill production list |
| Payments | Outstanding list with inline receive, payment history, receipts, 30-day overdue reminders |
| Expenses / Purchases | Simple cost entry; Purchases adds a supplier amount comparison |
| Reports | Monthly management report, daily collections by payment mode |
| Settings | Company masters (read-only; points the user back at the sheet) plus "Backup spreadsheet data now" |
| Staff Login | Create, update, reset, force-logout and delete staff logins with job reassignment |
| Cancellation Report | Cancelled bills with reason and reversed amount |
| Costing Tools | Cost-plus-markup calculator and a paper-cutting / pieces-per-sheet estimator |
| Customer Reports | Top 50 customers by sales, inactive customers by 30/60/90/180 days |
| Advanced Tools | Generic form over 13 side tables (follow-ups, discount approvals, artwork, outsource, special rates, credit limits, portal links, purchase rates, message log, AI prompt, quantity tiers, staff stats, WhatsApp template) |
| Change Password | Self-service password change |

### 1.3 Line-item pricing model

Each bill and quotation stores its lines as JSON in one cell. A line is:

```json
{ "desc": "Flex Printing", "qty": 1, "rate": 15, "amount": 450,
  "size": "10 × 3 ft", "width": 10, "height": 3, "unit": "ft",
  "rateType": "Sq.ft", "discount": 0, "material": "300 GSM", "finish": "F/B MATT LAM",
  "v72DesignCharge": 0, "v72Target": "Flex & Vinyl" }
```

- `unit` ∈ mm, cm, inch, ft. `rateType` ∈ Piece, Sq.ft, Sq.in, Job.
- `amount = max(0, qty × rate × area − discount)` where `area = 1` for Piece/Job, and for Sq.ft/Sq.in is `width × height` converted through inches.
- `size` is auto-filled as `W × H unit` whenever both dimensions are entered, but stays free text otherwise.
- Discount is a rupee amount per line. There is no percentage discount and no tax field.
- `v72DesignCharge` and `v72Target` are set at billing time and seed the production job.

### 1.4 Production state machine

Departments: **Designing, Digital Printing, Flex & Vinyl, Outsource, Direct Delivery**.

```
Design Pending → Designing → Approval Pending → Approved → Queued
Queued → Printing → Finishing → Ready            (in-house)
Queued → File Sent → In Production → Dispatched → Received → Ready   (Outsource)
Queued → Ready                                    (Direct Delivery)
Ready → Delivered
```

Supporting behaviour:
- **Direct Ready** button skips straight to Ready from any intermediate state, behind a confirmation.
- **Route / Forward** moves a job to another department, optionally naming a vendor and a vendor due date.
- **Design Ready** records the final design charge, the design file path, and the destination department in one action.
- The final design charge is written **back onto the bill** as an extra line `Designing Charges – <product>` carrying `v7ChargeFor: <job id>`.
- **Customer Informed** flags a Ready job as called; Ready-and-not-informed is the "Call Pending" worklist.
- Jobs carry an assigned username, a design/artwork file path, and a vendor.
- The workspace polls the server every 15 seconds and silently re-renders when the job list changes.

### 1.5 Enquiries

`V7Enquiries` captures pre-bill leads: customer, phone, product, specification, qty, committed rate, staff, follow-up date, note. Statuses: New Enquiry, Follow-up Pending, Customer Revisited, Order Confirmed, Order Lost, On Hold, No Response.

### 1.6 Price intelligence

On the quotation form each line has "Find previous prices". The client builds a normalised key from `desc, size, width, height, unit, rateType, qty, material, finish` and asks the server for matches, which come back ranked with an `exact` flag. Only exact matches can be applied with one click; everything else is labelled "REFERENCE | …" and must be typed manually. A local index over active quotations gives an instant hint before the server replies. `SpecialRates` holds per-customer-phone agreed rates.

### 1.7 Users and permissions

- Five roles: **Owner, Accountant, Designer, Production, Office**.
- Fifteen granular permissions: Dashboard, New Bill, Quotation, Customer Search, Sales Register, Edit Bill, Pending Work, Update Jobs, Assign Jobs, Payments, Expenses, Purchases, Reports, Cancellation Report.
- Role presets fill the checkboxes; the owner can then tick anything.
- Owner-only: Settings, Staff Login, bill cancellation, the profit report, and the confidential Advanced tables.
- Production users are mapped to a department (`V7Departments`), which filters their workspace.
- Sessions use a server token held in a JS variable; the server can force-expire it ("Session expired" bounces the user to the login screen). Passwords are 8–100 characters. Last login is shown in staff admin.

### 1.8 Documents and messaging

- A5 portrait invoice and quotation, printed two ways: **A5 letterhead** (black ink, branding omitted) and **normal full colour**. The client measures rendered height and paginates rows itself, refusing to print if a single row cannot fit.
- Job card and payment receipt print as plain HTML.
- WhatsApp is a `wa.me` deep link with a pre-filled message; the PDF is attached by hand.

### 1.9 Audit trail

Four separate logs, all in use:

| Tab | Rows today | Contents |
| --- | --- | --- |
| `ERP Activity` | 159 | timestamp, username, role, action, reference |
| `V7Events` | 112 | timestamp, reference, event, staff, JSON detail of the change |
| `Bill Revision Log` | 1 | before/after item JSON and old/new totals with a reason |
| `Cancellation Log` | 4 | bill, reason, adjustment type, reversed amount |

### 1.10 Visual design

Worth copying as-is. Fixed 205 px dark sidebar (`#202830`), fixed 60 px white top bar, page background `#eef1f5`, MadWits yellow `#ffca00` for primary buttons and `#e4b000` for bars. Six KPI tiles in fixed brand colours (teal `#0796b6`, green `#39936b`, blue `#3589c8`, red `#c84759`, purple `#7559a8`, teal `#168b81`). Tables use a near-black header with yellow text. Breakpoints at 1200 / 850 / 550 px collapse the tile grid and finally the sidebar. Job cards are bordered left in green when Ready/Delivered, amber otherwise.

---

## 2. What we have today

| Area | Our system | His system |
| --- | --- | --- |
| Central record | `jobs` — one row is an inquiry that becomes an order, one category, one quantity | Bill with many lines; one production job per line |
| Quotation | A lifecycle status on the job | A separate numbered document with its own register |
| Line items | None | JSON array with size, unit, rate type, discount, material, finish |
| Pricing | `quoted_amount`, `final_amount` | Area-based pricing, per-line discount, design charges |
| Production | `workflow_stages` per `print_category`, linear next/previous | Fixed status machine plus department routing and vendors |
| Attribution | `job_status_history.updated_by_user_id`, chosen from a dropdown | Logged-in user, plus an assigned user per job |
| Roles | `ADMIN` / `STAFF`, identical operational rights | 5 roles × 15 permissions |
| Payments | `payments` against a job | Receipts against a bill, negative rows for refunds |
| Documents | `web/src/lib/billPdf.ts` | A5 invoice/quotation, job card, receipt |
| Audit | `job_status_history` | Four logs covering logins, edits, cancellations and every V7 action |
| Expenses / purchases / vendors / traders | None | Present (mostly unused) |

Backend surface today: `auth`, `users`, `customers`, `print_categories`, `workflow_stages`, `jobs`, `payments`, `dashboard`. Frontend today: dashboard, enquiries, customers, jobs, production, payments, categories, staff, reports.

The gap is not cosmetic. Reaching parity means adding a **billing document layer** underneath everything we already built, and that is a material change to `docs/01`, `docs/03`, `docs/04` and `docs/05`.

---

## 3. Errors in his version that we should fix

Ordered by how much damage each one does.

**3.1 Client-side permission enforcement.** `can()` and `allowed()` only decide what to render. The Cancel button is hidden with `USER.role === 'Owner'` in the browser. Whether `rpc()` re-checks on the server is **unverified**; if it does not, any logged-in user can cancel a bill. We enforce on the server, always.

**3.2 The whole database is shipped to every browser.** `getData` returns all Bills, Quotations, Jobs, Payments, Customers and Products on every login, every refresh, and the V7 poll repeats every 15 seconds. A Designer who can only see "Pending Work" still receives every customer phone number and every bill total in `D`. This is both a privacy problem and the thing that will kill performance first. We paginate and filter server-side.

**3.3 Money and phone numbers are floats.** Phones land in the sheet as `9820809898.0`; a leading zero or a `+91` would be lost, and the WhatsApp number in Settings is stored as `9820589898.0`. Amounts are JS numbers rounded with `Math.round(x*100)/100`. We already use `Numeric(12,2)` and text phones; keep it that way.

**3.4 Refunds are negative payments with the reason stuffed into the Mode column.** `REC005 | MAD001 | -3250 | Refund already completed`. Consequences: "Daily collections by payment mode" lists `Refund already completed` as if it were a payment mode; gross collections cannot be separated from refunds; and there is no link from the refund row back to the cancellation. We model a payment as positive-only and add an explicit refund/adjustment record referencing the original payment.

**3.5 Two parallel job systems that have already drifted.** The legacy `Jobs` tab (JOB001…, one row per bill) and `V7Jobs` (JOB7-…, one row per line) are both written and both displayed. They disagree today: bill MAD016 is `Printing` in `Jobs` and `In Production` in `V7Jobs`; staff is `Nikul Ravariya` in one and `VISHWAS` in the other. The `Import Orders` screen exists only to paper over this drift. We keep one production record.

**3.6 Two namespaces for people.** The `Staff` tab holds display names (`vishwas`, `Vishwas Gothi`, `Mahesh Koli`, `Nikul Ravariya`) while logins are `VISHWAS`, `MAHESH`, `MEVO`, `LAXMI`, `MANOJ`. Jobs are assigned from one list and attributed from the other, so "who did this" is not answerable reliably. Note `Vishwas Gothi` and `vishwas` are two separate staff rows. We use one `users` table for both.

**3.7 Mixed date types.** `V7Jobs.Due` holds `2026-11-30T18:30:00.000Z` (IST midnight stored as UTC) on some rows and a plain `2026-12-03 00:00:00` on others. Comparisons such as `r[4] <= D.today` mix the two. Any report that buckets by day is off by one for part of the data. We standardise on `date` for business days and `timestamptz` for events, with `Asia/Kolkata` boundaries defined once.

**3.8 Issued invoices are mutable.** Edit replaces the entire item array after a free-text reason prompt, and only the totals plus before/after JSON land in `Bill Revision Log`. A printed invoice can therefore change after the customer has it. We make issued documents immutable and require a revision document.

**3.9 Design charges are retro-fitted bill lines.** The production screen appends `Designing Charges – <product>` to the bill's JSON with a `v7ChargeFor` back-reference. Any later edit of that bill re-serialises the array and can duplicate or drop the charge. We make the design charge a first-class field on the line, with the invoice total derived.

**3.10 Discount approval is decorative.** `DiscountApprovals` and the "Request discount approval" button exist, but the save path does not wait for or check an approval, and the table is empty after a month. Either enforce it or remove it.

**3.11 Free-text products poison the price history.** The master contains `Sticker` and `Sticker Printing`, `Flex Printing` and `Star Flex Printing`; the real data contains `Flex Prinitng`, `Cerificate Printing`, `sablimation print`. `priceKey` matches on exact normalised text, so a typo silently means "no previous price found", and `+ Save Product` adds the typo to the master. We pin lines to a product record and keep the typed text as a label.

**3.12 Rate type is easy to get wrong and nothing notices.** MAD008 prices a 3×4 ft flex as `Piece` at ₹800; MAD013 prices a 10×3 ft flex as `Sq.ft` at ₹15. Both are accepted. We validate that a line with dimensions and an area product uses an area rate type.

**3.13 Manual DD/MM/YYYY date entry.** The delivery-date field is a text input that throws "Enter date in DD/MM/YYYY format". Use a date picker.

**3.14 No tax model at all.** The printed terms say "All prices are exclusive of GST", but there is no tax field, no GSTIN and no HSN. If he ever needs a GST invoice the document layer has to be rebuilt. Decide now (section 7).

**3.15 Numbering has no visible concurrency guard.** Bill numbers are `MAD` + a counter; whether the server takes a lock is **unverified**. Two simultaneous saves can collide. We allocate numbers inside the database transaction.

**3.16 Masters are not editable in the app.** The Settings screen tells the user to go and edit the Google Sheet, which also means transaction tabs are one slip away from manual corruption.

**3.17 Printing depends on pop-ups and manual attachment.** "Save PDF from print window, attach it in WhatsApp, then Send." Also, the client measures DOM heights to paginate and disables printing outright when one row is too tall. Server-side PDF removes both problems.

**3.18 Session lives only in a JS variable.** A page refresh logs the user out; a slow save shows "Server response delayed. Reload the page before retrying a save."

**3.19 Fixed 1000-row ranges.** `Bills`, `Quotations`, `Jobs` and `Customers` are all `A1:H1000` / `A1:C1000`. At roughly 24 bills in the first two days of December, the register fills within a year.

---

## 4. Duplication to collapse

Decision C5 keeps every **feature**. What this section removes is every case where one fact is stored or presented twice. Each row below says what survives.

Context worth keeping in mind during Phase K: fourteen of his tabs still hold nothing but a header row after a month of live use — `SpecialRates`, `V7Traders`, `V7TraderRates`, `V7TraderWork`, `CreditLimits`, `QuoteFollowups`, `Artwork`, `Outsource`, `DiscountApprovals`, `PortalLinks`, `PurchaseRates`, `MessageLog`, `Expenses`, `Purchases`. We build them, but they need real workflows and entry points, because in their current form nobody used them.

| Duplication | What survives |
| --- | --- |
| Legacy `Jobs` tab and `V7Jobs`, plus the `Pending Work` screen alongside the V7 workspace | One production record, one production screen. This is the fix for error 3.5 |
| `legacyDashboard` / `legacyReports` / the SVG `chart()` helper alongside the newer tile dashboard | One dashboard, one report screen |
| `Import Orders` | Nothing. Jobs are created in the same transaction as the bill, so there is never a bill without jobs to import |
| `Artwork` and `Outsource` tabs versus the `File`, `Vendor` and `Vendor due` columns on each job | The job columns. Artwork versioning and outsource cost become fields on the job, surfaced in the production screen |
| Three supplier lists: `V7Vendors`, `Outsource.Supplier`, `PurchaseRates.Supplier` | One `vendors` table referenced by all three |
| Two staff namespaces: the `Staff` tab and the login accounts | One `users` table. This is the fix for error 3.6 |
| `Products.Rate` (all zeros) versus the price-history lookup | Both, but with distinct meaning: the product rate becomes a real default list price, the history stays the per-customer evidence |
| `Terms` and `BillTerms` settings, byte-identical today | One terms record per document type, so they can legitimately differ |
| `SpecialRates` and `CreditLimits` versus the price history and outstanding report | All kept, but a special rate must apply itself on the billing form and a credit limit must actually block or warn on save. Otherwise they stay empty again |
| The "Saved quotations" table on the Quotation screen versus the register | The register, filtered to quotations |
| The Advanced Tools screen | Nothing as a screen. Its 13 actions move into the screens they belong to: follow-ups onto the quotation, artwork and outsource onto the job, special rates and credit limits onto the customer, purchase rates onto purchases, discount approvals into the billing save path, staff stats into reports |
| Advanced Tools `ai` action | Dropped. An open prompt passthrough with cost and data-leak risk, and no defined use |
| Client-side A5 pagination (`unifiedPrint`) measuring DOM heights | Server-side PDF with real pagination |
| `MessageLog` + the inert MSG91 panel | One messaging log, written by the WhatsApp share action, so it records something |

---

## 5. Where his build conflicts with our approved documents

These need an explicit decision before any code is written, per `AGENTS.md` change control.

| # | Conflict | `docs` reference | Status |
| --- | --- | --- | --- |
| C1 | His central record is a multi-line bill. Ours is `jobs`, one inquiry per row with a single category and quantity | `01` §6, `03` | **Decided** — adopt the document layer |
| C2 | He has 5 roles and a 15-permission matrix. We approved `ADMIN` / `STAFF` with identical operational rights | `01` §3, `05` | **Decided** — adopt his model |
| C3 | Our BRD requires an attribution dropdown decoupled from the logged-in identity. His system attributes to the logged-in user and separately assigns an owner to each job | `01` §3, `05` | **Decided** — record both |
| C4 | Our workflow is configurable stages per print category. His is a fixed status machine plus department routing, which is a different axis | `01` §8 | **Decided** — his status machine, configurable departments |
| C5 | Expenses, purchases, vendors and supplier rates are supplier/accounting features our BRD lists as out of scope | `01` §13 | **Decided** — build them |
| C6 | Customer portal links are out of scope | `01` §13 | **Decided** — not built |
| C7 | WhatsApp deep links are already in his build and close to our "no automated messaging" line | `01` §13 | **Decided** — deep links only |
| C8 | Tax: his printed terms say prices exclude GST, but no tax is modelled. Our BRD puts GST out of scope | `01` §13 | **Decided** — no tax model |

---

## 6. Proposed phased plan

Backend-and-database first, per `AGENTS.md`. Each phase ends with migrations applied, tests green, and a written report. Nothing starts until section 7 is answered.

**Phase A — Document updates.** C1–C8 are resolved in section 0. Update `docs/01` (§3 roles and attribution, §6 job model, §8 workflow, §13 scope), `docs/03` (new tables), `docs/04` (new endpoints), `docs/05` (5 roles, 15 permissions, dual attribution) and `docs/06` (phases B–L) to match. No code.

**Phase B — Document layer.** New tables: `documents` (bill or quotation, number, customer, dates, status, totals), `document_items` (description, product reference, size, width, height, unit, rate type, qty, rate, discount, design charge, material, finish, computed amount), `document_revisions`, `document_cancellations`, `number_sequences`. Amount computation and the area conversion move into a tested service. Bill numbering is allocated inside the transaction. Issued documents become immutable; edits produce a revision.

**Phase C — Production rework.** One job per document line, created in the same transaction as the bill. Per C4: the status machine from §1.4 with explicit allowed transitions, and `departments` as a configurable table seeded with his five (Designing, Digital Printing, Flex & Vinyl, Outsource, Direct Delivery). Vendors become records. Route, direct-ready, assign, file path, vendor due and customer-informed are all supported, and every one of them writes to `job_status_history` with both the operator and the attributed person (C3). The existing `workflow_stages` model is retired; migrate its data rather than dropping it.

**Phase D — Roles and permissions.** Whatever C2 resolves to, enforced server-side on every endpoint, with tests that a non-owner cannot cancel, cannot read other roles' data, and cannot escalate. Plus last-login, force-logout, password change and staff deletion with job reassignment.

**Phase E — Payments, cancellation, refunds.** Receipts against a document, positive amounts only. Explicit refund and adjustment records linked to the cancellation and to the original receipt. Cancellation with reason and adjustment type. Outstanding, ageing and collections-by-mode reports that exclude refunds from gross collections.

**Phase F — Enquiries.** The lead pipeline from §1.5 with its seven statuses, follow-up dates, and conversion into a bill without re-keying.

**Phase G — Price intelligence.** Server-side previous-price search on the normalised key, exact versus reference ranking, and the "exact only can be applied" rule. Products become records; typed text stays as a label.

**Phase H — Documents and sharing.** Server-rendered A5 invoice, quotation, job card and payment receipt, in both letterhead and full-colour variants. A share action that produces the PDF and the WhatsApp text together.

**Phase I — Dashboard and reports parity.** The tiles, donut, 7-day and 12-month charts, pending-jobs and call-pending lists, monthly management report, daily collections by mode, top customers, inactive customers. All derived, none hardcoded.

**Phase J — UI parity.** Port the shell, palette, tile grid, table styling, job-card styling and breakpoints from §1.10 into `web/`. Replace manual date text fields with pickers.

**Phase K — Data migration and parallel run.** Import the live sheet: ~1000 customers, 24 bills with their line JSON, 3 quotations, 38 payment rows (including the 4 negative refund rows, converted to explicit refunds), 35 V7 jobs, 4 cancellations, 1 revision, 271 audit rows. Normalise phones to text, dates to `Asia/Kolkata`, and amounts to decimal. The importer must be **idempotent and re-runnable**, because both systems run in parallel until cutover: every run reconciles bill count, sales total, collections total and outstanding against the sheet and reports any difference. Cutover happens only after a clean reconciliation on a run the owner has reviewed.

**Phase L — Remaining parity modules.** Per C5: expenses, purchases and the supplier amount comparison; traders, trader rates and the unbilled work ledger; credit limits and special rates wired into the billing form; discount approvals enforced in the save path; purchase rates; in-house and outsource rate books on Purchases; costing tools. Sequenced last because nothing else depends on them and none of them hold data today. Rate book rows are a price diary only and must not mix with purchases, bills or reports.

---

## 7. Outstanding

**Apps Script project ID.** Everything in section 1 is derived from the decoded client and the live data. The server file would let us verify three things we currently infer: whether bill numbering takes a lock, whether `rpc` re-checks permissions server-side (error 3.1), and how `productHistory` ranks exact against reference matches. Not a blocker for Phase A, but it should land before Phase B freezes the numbering and permission design.

To get it: open the web app's Apps Script project, then Project Settings → IDs → Script ID.
