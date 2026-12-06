"""Idempotent import of the customer's Google Sheets ERP export (.xlsx). See docs/10 phase K.

Re-running is safe: every row is matched on its natural key (bill/quote/receipt number,
customer phone + name, product/vendor name) and updated instead of duplicated.
Stored line amounts and totals are kept as the sheet recorded them; the report lists
every place where our formula disagrees so the owner can review before cutover.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Customer, User
from app.models.erp import (
    Department,
    Document,
    DocumentCancellation,
    DocumentItem,
    DocumentRevision,
    Expense,
    NumberSequence,
    PaymentAdjustment,
    Product,
    ProductionJob,
    Purchase,
    Receipt,
    Setting,
    Vendor,
)
from app.services.erp.common import money, normalize_phone
from app.services.erp.pricing import line_amount

IST = ZoneInfo("Asia/Kolkata")
RATE_TYPES = {"piece": "PIECE", "sq.ft": "SQ_FT", "sq.in": "SQ_IN", "job": "JOB"}
MODES = {"cash": "CASH", "upi": "UPI", "card": "CARD", "bank": "BANK", "credit": "CREDIT"}
JOB_STATUS = {
    "design pending": "DESIGN_PENDING", "designing": "DESIGNING", "approval pending": "APPROVAL_PENDING",
    "approved": "APPROVED", "queued": "QUEUED", "printing": "PRINTING", "finishing": "FINISHING",
    "file sent": "FILE_SENT", "in production": "IN_PRODUCTION", "dispatched": "DISPATCHED",
    "received": "RECEIVED", "ready": "READY", "delivered": "DELIVERED", "cancelled": "CANCELLED",
}
DESIGN_STATUSES = {"DESIGN_PENDING", "DESIGNING", "APPROVAL_PENDING", "APPROVED"}
CANCEL_TYPES = {"refund already completed": "REFUND_COMPLETED", "duplicate payment entry": "DUPLICATE_PAYMENT_ENTRY"}
SETTING_KEYS = {"Company", "Tagline", "Address", "Mobile", "WhatsApp", "Email", "Website", "QuoteValidity"}
NOT_IMPORTED = ("SpecialRates", "V7Enquiries", "V7Traders", "V7TraderRates", "V7TraderWork", "CreditLimits",
                "QuoteFollowups", "Artwork", "Outsource", "DiscountApprovals", "PurchaseRates")
FLEX = re.compile(r"flex|vinyl|banner|standee", re.I)


def _rows(wb, name: str) -> list[tuple]:
    if name not in wb.sheetnames:
        return []
    rows = wb[name].iter_rows(min_row=2, values_only=True)
    return [tuple(r) + (None,) * (20 - len(r)) for r in rows if r and r[0] not in (None, "")]


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if s.endswith("Z"):
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(IST).date()
    return datetime.fromisoformat(s[:19]).date()


def _ts(v) -> datetime | None:
    if v in (None, "", 0, 0.0):
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=IST) if v.tzinfo is None else v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(UTC)


def _dec(v) -> Decimal:
    if v in (None, ""):
        return Decimal(0)
    return Decimal(repr(v)) if isinstance(v, float) else Decimal(str(v))


class Importer:
    def __init__(self, db: Session, wb, actor: User) -> None:
        self.db, self.wb, self.actor = db, wb, actor
        self.report: dict[str, list] = defaultdict(list)
        self.counts: dict[str, int] = defaultdict(int)
        self.customers: dict[tuple[str, str], Customer] = {}
        self.depts = {d.name: d for d in db.scalars(select(Department))}
        self.users = {u.username.lower(): u for u in db.scalars(select(User))}
        self.users.update({u.display_name.lower(): u for u in db.scalars(select(User))})

    # ---------- masters ----------

    def settings(self) -> None:
        for key, value, *_ in _rows(self.wb, "Settings"):
            target = "BillTerms" if key == "Terms" else key if key in SETTING_KEYS else None
            if target is None:
                continue
            value = _text(value)
            row = self.db.get(Setting, target)
            if row is None:
                self.db.add(Setting(key=target, value=value))
            else:
                row.value = value
            if target == "BillTerms":
                quote = self.db.get(Setting, "QuoteTerms")
                if quote is None:
                    self.db.add(Setting(key="QuoteTerms", value=value))
                elif not quote.value:
                    quote.value = value
            self.counts["settings"] += 1

    def customer(self, phone, name, address=None) -> Customer:
        digits = normalize_phone(_text(phone))
        name = _text(name) or "Unknown"
        key = (digits, name.lower())
        if key in self.customers:
            return self.customers[key]
        candidates = self.db.scalars(select(Customer).where(
            func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits}"))).all() if digits else []
        c = next((x for x in candidates if x.name.strip().lower() == name.lower()), None)
        if c is None:
            c = Customer(name=name, phone=digits or "0000000000", address=_text(address) or None)
            self.db.add(c)
            self.db.flush()
            self.counts["customers_created"] += 1
        elif address and not c.address:
            c.address = _text(address)
        self.customers[key] = c
        return c

    def customers_tab(self) -> None:
        for phone, name, address, *_ in [(*r, None, None)[:3] for r in _rows(self.wb, "Customers")]:
            self.customer(phone, name, address)
            self.counts["customers"] += 1

    def products(self) -> None:
        for name, rate, *_ in [(*r, None)[:2] for r in _rows(self.wb, "Products")]:
            name = _text(name)
            p = self.db.scalar(select(Product).where(func.lower(Product.name) == name.lower()))
            if p is None:
                self.db.add(Product(name=name, default_rate=_dec(rate), default_rate_type="PIECE"))
            else:
                p.default_rate = _dec(rate)
            self.counts["products"] += 1

    def vendor(self, name) -> Vendor | None:
        name = _text(name)
        if not name:
            return None
        v = self.db.scalar(select(Vendor).where(func.lower(Vendor.name) == name.lower()))
        if v is None:
            v = Vendor(name=name)
            self.db.add(v)
            self.db.flush()
        return v

    def vendors(self) -> None:
        for (name, *_) in _rows(self.wb, "V7Vendors"):
            self.vendor(name)
            self.counts["vendors"] += 1

    def staff_departments(self) -> None:
        for username, dept_name, *_ in [(*r, None)[:2] for r in _rows(self.wb, "V7Departments")]:
            user = self.users.get(_text(username).lower())
            dept = self.depts.get(_text(dept_name))
            if user is None:
                self.report["unmatched_staff"].append(_text(username))
            elif dept is not None and user.department_id is None:
                user.department_id = dept.id

    # ---------- documents ----------

    def _items(self, raw: str) -> tuple[list[dict], dict[str, Decimal]]:
        lines = json.loads(raw or "[]")
        charges: dict[str, Decimal] = {}
        kept = []
        for line in lines:
            if line.get("v7ChargeFor"):
                charges[line["v7ChargeFor"]] = charges.get(line["v7ChargeFor"], Decimal(0)) + _dec(line.get("amount"))
            else:
                kept.append(line)
        return kept, charges

    def document(self, row, doc_type: str, job_rows: dict[str, list]) -> Document | None:
        number, doc_date, phone, name, delivery, items_json, total, status = (*row, None, None)[:8]
        number = _text(number)
        lines, charges = self._items(items_json)
        customer = self.customer(phone, name)
        doc = self.db.scalar(select(Document).where(Document.number == number))
        if doc is None:
            doc = Document(number=number, doc_type=doc_type, customer_id=customer.id, created_by_user_id=self.actor.id,
                           attributed_user_id=self.actor.id, doc_date=_date(doc_date) or date.today())
            self.db.add(doc)
            self.db.flush()
            self.counts[f"{doc_type.lower()}s_created"] += 1
        doc.customer_id = customer.id
        doc.customer_address = customer.address
        doc.doc_date = _date(doc_date) or doc.doc_date
        doc.delivery_date = _date(delivery)
        doc.status = "CANCELLED" if _text(status).lower() == "cancelled" else "ACTIVE"
        existing = {i.position: i for i in self.db.scalars(select(DocumentItem).where(DocumentItem.document_id == doc.id))}
        jobs_by_line = {int(_dec(j[2])): j for j in job_rows.get(number, [])}
        for pos, line in enumerate(lines, start=1):
            item = existing.get(pos) or DocumentItem(document_id=doc.id, position=pos)
            rate_type = RATE_TYPES.get(_text(line.get("rateType")).lower(), "PIECE")
            width = _dec(line.get("width")) or None
            height = _dec(line.get("height")) or None
            item.description = _text(line.get("desc"))[:300] or "Item"
            item.size_text = _text(line.get("size")) or None
            item.width, item.height = width, height
            item.unit = line.get("unit") if line.get("unit") in ("mm", "cm", "inch", "ft") else "inch"
            item.rate_type = rate_type
            item.quantity = _dec(line.get("qty")) or Decimal(1)
            item.rate = _dec(line.get("rate"))
            item.discount = money(line.get("discount"))
            item.material = _text(line.get("material")) or None
            item.finish = _text(line.get("finish")) or None
            item.amount = money(line.get("amount"))
            job_row = jobs_by_line.get(pos - 1)
            charged = charges.get(_text(job_row[0])) if job_row else None
            item.design_charge = money(charged if charged is not None else line.get("v72DesignCharge"))
            target = _text(line.get("v72Target")) or ("Flex & Vinyl" if FLEX.search(item.description) else "Digital Printing")
            item.target_department_id = (self.depts.get(target) or self.depts.get("Digital Printing")).id
            item.needs_design = True
            if pos not in existing:
                self.db.add(item)
            if item.rate_type in ("SQ_FT", "SQ_IN") and not (width and height):
                self.report["area_lines_without_size"].append(f"{number} line {pos}")
            else:
                formula = line_amount(quantity=item.quantity, rate=item.rate, width=width, height=height,
                                      unit=item.unit, rate_type=item.rate_type, discount=item.discount)
                if formula != item.amount:
                    self.report["line_amount_mismatch"].append(f"{number} line {pos}: sheet {item.amount} formula {formula}")
        self.db.flush()
        items = self.db.scalars(select(DocumentItem).where(DocumentItem.document_id == doc.id)
                                .order_by(DocumentItem.position)).all()
        unmatched = set(charges) - {_text(j[0]) for j in job_rows.get(number, [])}
        if unmatched and items:
            self.report["design_charges_without_job"].append(f"{number}: {sorted(unmatched)}")
            items[0].design_charge = money(items[0].design_charge) + money(sum((charges[k] for k in unmatched), Decimal(0)))
        for i in items:
            i.is_removed = i.position > len(lines)
        doc.total = sum((money(i.amount) + money(i.design_charge) for i in items if not i.is_removed), money(0))
        if money(total) != money(doc.total):
            self.report["total_mismatch"].append(f"{number}: sheet {money(total)} ours {doc.total}")
        return doc

    def jobs_for(self, doc: Document, job_rows: dict[str, list], legacy: dict[str, str]) -> None:
        items = self.db.scalars(select(DocumentItem).where(DocumentItem.document_id == doc.id,
                                                          DocumentItem.is_removed.is_(False))).all()
        by_line = {int(_dec(j[2])): j for j in job_rows.get(doc.number, [])}
        for item in items:
            job = self.db.scalar(select(ProductionJob).where(ProductionJob.document_item_id == item.id))
            row = by_line.get(item.position - 1)
            target = self.db.get(Department, item.target_department_id)
            if row is not None:
                (jid, _bill, _line, _phone, _cust, _prod, _spec, due, dept_name, status, assigned, file_loc,
                 vendor, _updated, charge, informed, vendor_due) = (*row, *([None] * 17))[:17]
                status = JOB_STATUS.get(_text(status).lower(), "QUEUED")
                dept = self.depts.get(_text(dept_name)) or target
            else:
                jid, due, assigned, file_loc, vendor, charge, informed, vendor_due = (None,) * 8
                status = JOB_STATUS.get(legacy.get(doc.number, "").lower(), "QUEUED")
                dept = self.depts["Designing"] if status in DESIGN_STATUSES else target
            if status in DESIGN_STATUSES:
                dept = self.depts["Designing"]
            elif dept.kind == "DESIGN":
                dept = target
            if doc.status == "CANCELLED" and status != "DELIVERED":
                status = "CANCELLED"
            if job is None:
                job = ProductionJob(job_number=f"JOB-{doc.number}-{item.position}", document_id=doc.id,
                                    document_item_id=item.id, customer_id=doc.customer_id, department_id=dept.id,
                                    status=status)
                self.db.add(job)
                self.counts["jobs_created"] += 1
            job.department_id, job.status = dept.id, status
            job.target_department_id = target.id if target else None
            job.customer_id = doc.customer_id
            job.due_date = _date(due) or doc.delivery_date
            job.file_location = _text(file_loc) or None
            v = self.vendor(vendor)
            job.vendor_id = v.id if v else None
            job.vendor_due_date = _date(vendor_due)
            job.final_design_charge = money(charge) if charge not in (None, "") else None
            job.customer_informed_at = _ts(informed) if status == "READY" else None
            user = self.users.get(_text(assigned).lower()) if assigned else None
            job.assigned_user_id = user.id if user else None
            if assigned and user is None:
                self.report["unmatched_assignee"].append(f"{doc.number}: {_text(assigned)}")
            if jid:
                job.notes = f"Imported from {jid}"

    def payments(self) -> None:
        cancel_log = {_text(r[1]): r for r in _rows(self.wb, "Cancellation Log")}
        for number, paid_on, bill, amount, mode, *_ in [(*r, None)[:5] for r in _rows(self.wb, "Payments")]:
            number, bill = _text(number), _text(bill)
            doc = self.db.scalar(select(Document).where(Document.number == bill))
            if doc is None:
                self.report["payments_without_bill"].append(number)
                continue
            amount = _dec(amount)
            if amount > 0:
                r = self.db.scalar(select(Receipt).where(Receipt.number == number))
                if r is None:
                    r = Receipt(number=number, document_id=doc.id, amount=money(amount), mode="OTHER",
                                paid_on=_date(paid_on) or doc.doc_date, created_by_user_id=self.actor.id)
                    self.db.add(r)
                    self.counts["receipts_created"] += 1
                r.amount, r.document_id = money(amount), doc.id
                r.mode = MODES.get(_text(mode).lower(), "OTHER")
                r.paid_on = _date(paid_on) or doc.doc_date
            elif amount < 0:
                tag = f"[{number}]"
                adj = self.db.scalar(select(PaymentAdjustment).where(
                    PaymentAdjustment.document_id == doc.id, PaymentAdjustment.reason.like(f"%{tag}")))
                log = cancel_log.get(bill)
                reason = f"{_text(log[2]) if log else 'Refund'} {tag}"
                kind = "DUPLICATE_ENTRY" if "duplicate" in _text(mode).lower() else "REFUND"
                if adj is None:
                    adj = PaymentAdjustment(document_id=doc.id, amount=money(-amount), kind=kind, reason=reason,
                                            adjusted_on=_date(paid_on) or doc.doc_date, created_by_user_id=self.actor.id)
                    self.db.add(adj)
                    self.counts["refunds_created"] += 1
                adj.amount = money(-amount)
        self.db.flush()
        for bill, row in cancel_log.items():
            doc = self.db.scalar(select(Document).where(Document.number == bill))
            if doc is None:
                continue
            doc.status = "CANCELLED"
            c = self.db.scalar(select(DocumentCancellation).where(DocumentCancellation.document_id == doc.id))
            if c is None:
                c = DocumentCancellation(document_id=doc.id, reason=_text(row[2]) or "Imported", adjustment_type="UNPAID_CANCELLATION",
                                         reversed_amount=0, created_by_user_id=self.actor.id)
                self.db.add(c)
                self.db.flush()
            c.adjustment_type = CANCEL_TYPES.get(_text(row[3]).lower(), "UNPAID_CANCELLATION")
            c.reversed_amount = money(row[4])
            for adj in self.db.scalars(select(PaymentAdjustment).where(PaymentAdjustment.document_id == doc.id)):
                adj.cancellation_id = c.id
            paid = sum((money(r.amount) for r in self.db.scalars(select(Receipt).where(Receipt.document_id == doc.id))), money(0))
            back = sum((money(a.amount) for a in self.db.scalars(select(PaymentAdjustment).where(PaymentAdjustment.document_id == doc.id))), money(0))
            if paid - back != 0:
                self.report["cancelled_with_net_money"].append(f"{bill}: received {paid}, reversed {back}")

    def revisions(self) -> None:
        for ts, bill, user, reason, before, after, old_total, new_total in [(*r, *([None] * 8))[:8] for r in _rows(self.wb, "Bill Revision Log")]:
            doc = self.db.scalar(select(Document).where(Document.number == _text(bill)))
            if doc is None:
                continue
            text = f"{_text(reason)} (by {_text(user)}, imported)"
            exists = self.db.scalar(select(DocumentRevision).where(DocumentRevision.document_id == doc.id,
                                                                   DocumentRevision.reason == text))
            if exists is None:
                self.db.add(DocumentRevision(document_id=doc.id, reason=text,
                                             before_state={"items": json.loads(before or "[]")},
                                             after_state={"items": json.loads(after or "[]")},
                                             old_total=money(old_total), new_total=money(new_total),
                                             created_by_user_id=self.actor.id))
                self.counts["revisions_created"] += 1

    def ledgers(self) -> None:
        for spent_on, desc, amount, *_ in [(*r, None, None)[:3] for r in _rows(self.wb, "Expenses")]:
            if not self.db.scalar(select(Expense).where(Expense.spent_on == _date(spent_on), Expense.description == _text(desc),
                                                        Expense.amount == money(amount))):
                self.db.add(Expense(spent_on=_date(spent_on), description=_text(desc), amount=money(amount),
                                    created_by_user_id=self.actor.id))
        for on, supplier, desc, amount, *_ in [(*r, None, None, None)[:4] for r in _rows(self.wb, "Purchases")]:
            v = self.vendor(supplier) or self.vendor("Unknown supplier")
            if not self.db.scalar(select(Purchase).where(Purchase.purchased_on == _date(on), Purchase.description == _text(desc),
                                                         Purchase.amount == money(amount))):
                self.db.add(Purchase(purchased_on=_date(on), vendor_id=v.id, description=_text(desc), amount=money(amount),
                                     created_by_user_id=self.actor.id))

    def bump_sequences(self) -> None:
        for scope, model in (("BILL", Document), ("QUOTATION", Document), ("RECEIPT", Receipt)):
            seq = self.db.scalar(select(NumberSequence).where(NumberSequence.scope == scope).with_for_update())
            col = model.number
            numbers = self.db.scalars(select(col).where(col.like(f"{seq.prefix}%"))).all()
            top = max((int(n[len(seq.prefix):]) for n in numbers if n[len(seq.prefix):].isdigit()), default=0)
            if top + 1 > seq.next_value:
                seq.next_value = top + 1

    def run(self) -> dict:
        self.settings()
        self.customers_tab()
        self.products()
        self.vendors()
        self.staff_departments()
        job_rows: dict[str, list] = defaultdict(list)
        for r in _rows(self.wb, "V7Jobs"):
            job_rows[_text(r[1])].append(r)
        legacy = {_text(r[1]): _text(r[6]) for r in _rows(self.wb, "Jobs")}
        for row in _rows(self.wb, "Quotations"):
            self.document(row, "QUOTATION", {})
        for row in _rows(self.wb, "Bills"):
            doc = self.document(row, "BILL", job_rows)
            self.db.flush()
            self.jobs_for(doc, job_rows, legacy)
        self.db.flush()
        self.payments()
        self.revisions()
        self.ledgers()
        self.bump_sequences()
        self.db.flush()
        for tab in NOT_IMPORTED:
            n = len(_rows(self.wb, tab))
            if n:
                self.report["tabs_with_rows_not_imported"].append(f"{tab}: {n}")
        return {"counts": dict(self.counts), "issues": dict(self.report), "reconciliation": self.reconcile()}

    def reconcile(self) -> dict:
        sheet_sales = sum((_dec(r[6]) for r in _rows(self.wb, "Bills") if _text(r[7]).lower() != "cancelled"), Decimal(0))
        sheet_paid = sum((_dec(r[3]) for r in _rows(self.wb, "Payments")), Decimal(0))
        ours_sales = self.db.scalar(select(func.coalesce(func.sum(Document.total), 0)).where(
            Document.doc_type == "BILL", Document.status == "ACTIVE"))
        receipts = self.db.scalar(select(func.coalesce(func.sum(Receipt.amount), 0)))
        refunds = self.db.scalar(select(func.coalesce(func.sum(PaymentAdjustment.amount), 0)))
        return {
            "bills": {"sheet": len(_rows(self.wb, "Bills")), "ours": self.db.scalar(select(func.count()).select_from(Document).where(Document.doc_type == "BILL"))},
            "active_sales": {"sheet": str(money(sheet_sales)), "ours": str(money(ours_sales))},
            "net_collections": {"sheet": str(money(sheet_paid)), "ours": str(money(receipts) - money(refunds))},
        }
