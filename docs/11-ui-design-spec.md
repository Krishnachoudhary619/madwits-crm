# MadWits — UI Design Specification

**Version:** 1.0
**Status:** Approved target for Phase J
**Source:** the two stylesheets and the render code of the shop's own `MadWits ERP V7.0` web app, decoded 06 Dec 2026 (`reference/gsheet/style0.css`, `style1.css`, `client_app.js`).

The goal is that a person using his app and then ours cannot tell the layout changed. Every value here is lifted from his running build, not invented. Where our Next.js app already differs, his value wins.

---

## 1. Palette

| Token | Value | Used for |
| --- | --- | --- |
| `--mw-sidebar` | `#202830` | Fixed left navigation background |
| `--mw-page` | `#eef1f5` | Application background behind cards |
| `--mw-surface` | `#ffffff` | Cards, sections, top bar |
| `--mw-ink` | `#181818` | Body text |
| `--mw-ink-muted` | `#667085` | Sub-labels, timestamps, hints |
| `--mw-yellow` | `#ffca00` | Primary button fill, header text on dark |
| `--mw-yellow-deep` | `#e4b000` | Bar-chart fill, current-month bar |
| `--mw-dark-btn` | `#252525` | Secondary button fill |
| `--mw-table-head` | `#222222` | Table header background, with `#ffca00` text |
| `--mw-sidebar-hover` | `#38434e` | Sidebar button hover |
| `--mw-sidebar-text` | `#e4e9f0` | Inactive sidebar label |
| `--mw-border` | `#dddddd` | Card borders, table row rules |
| `--mw-danger` | `#a33333` | Notice bar text |
| `--mw-cancel` | `#b91c1c` | Cancellation panel border |
| `--mw-ready` | `#18864b` | Left border of a Ready or Delivered job card |
| `--mw-progress` | `#ffca00` | Left border of an in-progress job card |

**KPI tile colours**, in this fixed order — they are how staff recognise a tile at a glance, so do not reassign them:

| Tile | Colour |
| --- | --- |
| Today Sales | `#0796b6` |
| Today Collection | `#39936b` |
| Monthly Sales | `#3589c8` |
| Outstanding | `#c84759` |
| Total Customers | `#7559a8` |
| Today Bills | `#168b81` |

**Department donut colours**: Designing `#e5b329`, Digital Printing `#3589c8`, Flex & Vinyl `#916cc9`, Outside Printing `#e39452`, Ready `#39936b`, Other `#77808d`.

---

## 2. Shell

- Top bar: fixed, full width, height `60px`, white, `box-shadow: 0 1px 5px #0002`, padding `12px 20px`, flex with `12px` gap. Contains the MadWits wordmark and the tagline in `#667085`.
- Sidebar: fixed, left `0`, top `60px` to bottom, width `205px`, background `#202830`, vertical flex, `4px` gap, `12px` padding, scrolls independently, `z-index: 4`.
- Sidebar buttons: full width, left-aligned text, padding `10px 12px`, font-size `13px`, radius `4px`, no shrink. Active item uses the yellow primary fill; inactive is transparent with `#e4e9f0` text and hovers to `#38434e`.
- Sidebar footer shows the signed-in user's name and role at `12px` in white, then Refresh and Logout.
- Content: `padding-left: 205px; padding-top: 60px`, inner padding `16px`, no max width.
- Notice bar sits above the content, `8px 20px`, bold, `#a33333`, and is hidden entirely when empty.

---

## 3. Components

**Card / section.** White, radius `10px`, padding `17px`, margin-bottom `14px`. The stat variant adds `border-top: 4px solid #ffca00` and `box-shadow: 0 2px 8px #0001`, with its value as a block element at `25px`.

**KPI tile.** Radius `6px`, padding `14px`, min-height `98px`, white text including the label, value as a block at `23px` with margin `9px 0 4px`, `overflow-wrap: anywhere`. Grid of six equal columns with `10px` gap.

**Button.** No border, radius `6px`, padding `11px 15px`, bold, `#ffca00` on `#181818` text. Secondary is `#252525` with white text.

**Input and select.** Padding `10px`, `1px solid #bbb`, radius `5px`, inherits the body font. Labels are block-level, bold, margin `8px 0`.

**Table.** Full width, collapsed borders. Header `#222` background with `#ffca00` text. Cells padding `10px`, left-aligned, `1px solid #ddd` bottom rule. Always wrapped in an `overflow: auto` container.

**Job card.** Bordered `1px solid #ddd` with a `5px` left border: `#18864b` when Ready or Delivered, `#ffca00` otherwise. Header row carries customer and product on the left and the status, bold, pushed right. Below it a metadata line at small size: job id, bill, department, due date, assigned user, vendor, vendor due. Action buttons sit at the bottom. The Direct Ready button is `#16803c` with white text and margin `6px 6px 6px 0`.

**Horizontal bar row.** Three-column grid `65px / minmax(20px,1fr) / 100px`, `8px` gap, `12px` font, value right-aligned and bold. Track `#eef1f5`, height `14px`, radius `3px`; fill `#e4b000`.

**Monthly column chart.** Twelve columns, `minmax(88px, 1fr)`, min-width `1056px`, horizontally scrollable. Well height `194px` with a `1px solid #aeb7c2` baseline and a repeating 25% gridline gradient. Bars `52%` wide, inset `24%`, radius `4px 4px 0 0`, `#3589c8`, and `#e4b000` for the current month. The value label floats just above each bar at `11px` bold `#263344`.

**Donut.** `140px` circle drawn with a `conic-gradient`, centred `88px` white hole showing the total at `24px` bold with a caption under it. Legend to the right: colour swatch `10px` square radius `2px`, label left, count right.

---

## 4. Responsive behaviour

| Breakpoint | Change |
| --- | --- |
| `≤ 1200px` | KPI tiles drop to three columns |
| `≤ 850px` | Sidebar narrows to `150px`, content padding follows; the two-up graph area and the donut grid stack |
| `≤ 550px` | Sidebar and top bar become static, the sidebar turns into a horizontal scrolling row of auto-width buttons, tiles go two across |

---

## 5. Formatting rules

- Currency: `₹` prefix, `en-IN` grouping, maximum two fraction digits. The price-history list is the one exception and shows up to six, because real unit rates include values like `13.87` and `2.33`.
- Dates display as `DD/MM/YYYY` in `Asia/Kolkata`. Timestamps add `HH:mm:ss` in 24-hour form.
- **Input dates use a date picker, not a text field.** His build asks the user to type `DD/MM/YYYY` and throws an error otherwise; that is defect 3.13 and we do not copy it.
- Empty lists say what is missing in a sentence — "No jobs in this list." — rather than rendering an empty table.
- The notice bar is the single place for transient status: "Saving…", "Saved MAD025", an error. Keep his wording where it is already clear.

---

## 6. Screens to reproduce

Dashboard, V7-style production workspace with its sub-tabs (Search, Production, Ready Jobs, Call Pending, Delivered, Enquiries, Trader Work, Setup), New Bill, Quotation, Customer Search, Sales Register, Payments, Expenses, Purchases, Reports, Settings, Staff Login, Cancellation Report, Costing Tools, Customer Reports, Change Password.

Two of his screens are deliberately not reproduced: **Pending Work**, because it is the legacy duplicate of the production workspace, and **Advanced Tools**, whose thirteen actions move into the screens where that work actually happens. Both are covered in `docs/10` section 4.

---

## 7. Interaction details worth copying

- **Customer picker.** Typing three digits of a phone or two letters of a name opens an inline suggestion panel, max 30 results, keyboard navigable with arrows, Enter and Escape, selected row highlighted `#fff0b3`. Picking fills name, phone and address and shows "Existing customer · N orders · ₹X".
- **Live line totals.** Entering width and height auto-fills the size text as `W × H unit`, and the amount recalculates on every keystroke. The document total updates with it.
- **Product autocomplete** from the product master, with a "+ Save Product" action on the line for a name that does not exist yet.
- **Previous prices** on a quotation line, debounced about 650 ms after typing stops. Exact matches are labelled `EXACT` and can be applied in one click; everything else is labelled `REFERENCE` with the note that specifications or quantity differ, and cannot be applied.
- **Production auto-refresh** every 15 seconds, suppressed while the tab is hidden, while a save is in flight, or while the user has unsaved edits on screen. Re-render only when the data actually changed.
- **Destructive actions confirm in place.** Cancellation opens an inline panel bordered `#b91c1c` showing the amount already received and requiring both a reason and an adjustment type. Staff deletion requires typing the username.
