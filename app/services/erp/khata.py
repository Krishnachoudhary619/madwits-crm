"""Customer khata (account book) built from existing bills and receipts."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Customer
from app.models.erp import Document, PaymentAdjustment, Receipt
from app.services.erp import documents as docs
from app.services.erp import payments as pay
from app.services.erp import perms
from app.services.erp.common import Conflict, Invalid, NotFound, log, money, setting


def _detail(material: str | None, finish: str | None, extra: str | None = None) -> str:
    parts = [p for p in (material, finish, extra) if p and str(p).strip()]
    return " · ".join(parts)


def _events(db: Session, customer_id: UUID) -> list[dict]:
    bills = db.scalars(
        select(Document)
        .where(
            Document.customer_id == customer_id,
            Document.doc_type == "BILL",
            Document.status == "ACTIVE",
        )
        .options(selectinload(Document.items))
        .order_by(Document.doc_date, Document.number)
    ).all()
    bill_ids = [b.id for b in bills]
    events: list[dict] = []
    for bill in bills:
        for item in bill.items:
            if item.is_removed:
                continue
            amount = money(item.amount) + money(item.design_charge)
            events.append({
                "kind": "JOB",
                "date": bill.doc_date.isoformat(),
                "name": item.description,
                "description": _detail(item.material, item.finish, bill.number),
                "qty": str(item.quantity),
                "rate": str(money(item.rate)),
                "udhari": str(amount),
                "jama": None,
                "amount": amount,
                "document_id": str(bill.id),
                "document_item_id": str(item.id),
                "receipt_id": None,
                "number": bill.number,
            })
    if not bill_ids:
        return events
    receipts = db.scalars(
        select(Receipt).where(Receipt.document_id.in_(bill_ids)).order_by(Receipt.paid_on, Receipt.number)
    ).all()
    bill_no = {b.id: b.number for b in bills}
    for r in receipts:
        events.append({
            "kind": "PAYMENT",
            "date": r.paid_on.isoformat(),
            "name": "Payment received",
            "description": _detail(r.mode, r.reference, bill_no.get(r.document_id)),
            "qty": None,
            "rate": None,
            "udhari": None,
            "jama": str(money(r.amount)),
            "amount": money(r.amount),
            "document_id": str(r.document_id),
            "document_item_id": None,
            "receipt_id": str(r.id),
            "number": r.number,
        })
    adjustments = db.scalars(
        select(PaymentAdjustment)
        .where(PaymentAdjustment.document_id.in_(bill_ids))
        .order_by(PaymentAdjustment.adjusted_on, PaymentAdjustment.created_at)
    ).all()
    for a in adjustments:
        events.append({
            "kind": "REFUND",
            "date": a.adjusted_on.isoformat(),
            "name": "Refund",
            "description": _detail(a.kind, a.reason, bill_no.get(a.document_id)),
            "qty": None,
            "rate": None,
            "udhari": str(money(a.amount)),
            "jama": None,
            "amount": money(a.amount),
            "document_id": str(a.document_id),
            "document_item_id": None,
            "receipt_id": str(a.receipt_id) if a.receipt_id else None,
            "number": None,
        })
    events.sort(key=lambda e: (e["date"], 0 if e["kind"] == "JOB" else 1 if e["kind"] == "PAYMENT" else 2, e["number"] or ""))
    return events


def _signed(row: dict) -> Decimal:
    if row["kind"] == "PAYMENT":
        return -money(row["amount"])
    return money(row["amount"])


def statement(db: Session, customer_id: UUID, date_from: date | None, date_to: date | None) -> dict:
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise NotFound("Customer not found.")
    all_rows = _events(db, customer.id)
    opening = money(0)
    visible: list[dict] = []
    for row in all_rows:
        d = row["date"]
        if date_from and d < date_from.isoformat():
            opening += _signed(row)
            continue
        if date_to and d > date_to.isoformat():
            continue
        visible.append(row)
    running = opening
    out_rows = []
    work = money(0)
    received = money(0)
    for row in visible:
        running += _signed(row)
        if row["kind"] in {"JOB", "REFUND"}:
            work += money(row["amount"])
        else:
            received += money(row["amount"])
        out_rows.append({**{k: v for k, v in row.items() if k != "amount"}, "balance": str(money(running))})
    lifetime_work = sum((_signed(r) for r in all_rows if r["kind"] != "PAYMENT"), money(0))
    lifetime_paid = sum((money(r["amount"]) for r in all_rows if r["kind"] == "PAYMENT"), money(0))
    outstanding = money(lifetime_work - lifetime_paid)
    jobs = sorted({r["name"] for r in all_rows if r["kind"] == "JOB"})
    return {
        "customer": {
            "id": str(customer.id),
            "name": customer.name,
            "phone": customer.phone,
            "address": customer.address,
            "business_name": customer.business_name,
        },
        "total_work": str(money(lifetime_work)),
        "total_received": str(money(lifetime_paid)),
        "outstanding": str(outstanding),
        "opening": str(opening),
        "period_work": str(work),
        "period_received": str(received),
        "closing": str(money(running)),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "job_names": jobs,
        "items": out_rows,
    }


def share_text(db: Session, data: dict) -> str:
    company = setting(db, "Company", "MadWits")
    c = data["customer"]
    start = data["date_from"] or "beginning"
    end = data["date_to"] or "today"
    return (
        f"Dear {c['name']}, {company} account statement ({start} to {end}) | "
        f"Work ₹{data['period_work']} | Received ₹{data['period_received']} | "
        f"Closing ₹{data['closing']}. Thank you."
    )


def receive(db: Session, user, customer_id: UUID, amount, mode: str, *,
            paid_on: date | None = None, notes: str | None = None) -> list[dict]:
    perms.check(user, "Payments")
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise NotFound("Customer not found.")
    remaining = money(amount)
    if remaining <= 0:
        raise Invalid("Amount must be greater than zero.")
    bills = db.scalars(
        select(Document)
        .where(
            Document.customer_id == customer.id,
            Document.doc_type == "BILL",
            Document.status == "ACTIVE",
        )
        .order_by(Document.doc_date, Document.number)
        .with_for_update()
    ).all()
    due_rows: list[tuple[Document, Decimal]] = []
    total_due = money(0)
    for doc in bills:
        due = docs.balance(db, doc)
        if due > 0:
            due_rows.append((doc, due))
            total_due += due
    if remaining > total_due:
        raise Conflict(f"Amount exceeds the outstanding of ₹{total_due}.")
    if total_due <= 0:
        raise Conflict("This account has no outstanding balance.")
    created = []
    left = remaining
    for doc, due in due_rows:
        if left <= 0:
            break
        take = min(left, due)
        receipt = pay.add_receipt(
            db, user, doc, take, mode, paid_on=paid_on, notes=notes, skip_perm=True,
        )
        created.append({**pay.serialize(receipt), "bill_number": doc.number})
        left -= take
    log(db, user, "addPayment", customer.phone, khata=True, amount=remaining)
    return created
