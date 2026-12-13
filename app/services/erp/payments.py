"""Receipts and refunds against bills."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dates import shop_today
from app.models import User
from app.models.erp import Document, PaymentAdjustment, Receipt
from app.services.erp import perms
from app.services.erp.common import Conflict, Invalid, NotFound, log, money, next_number, setting

MODES = ("CASH", "UPI", "CARD", "BANK", "CREDIT", "OTHER")


def add_receipt(db: Session, user: User, doc: Document, amount, mode: str, *,
                reference: str | None = None, paid_on: date | None = None,
                notes: str | None = None, skip_perm: bool = False) -> Receipt:
    if not skip_perm:
        perms.check(user, "Payments")
    from app.services.erp.documents import balance

    amount = money(amount)
    mode = (mode or "").upper()
    if mode not in MODES:
        raise Invalid("Select a payment mode.")
    if amount <= 0:
        raise Invalid("Amount must be greater than zero.")
    if doc.doc_type != "BILL" or doc.status != "ACTIVE":
        raise Conflict("Payments can only be recorded on active bills.")
    due = balance(db, doc)
    if amount > due:
        raise Conflict(f"Amount exceeds the balance of ₹{due}.")
    receipt = Receipt(number=next_number(db, "RECEIPT"), document_id=doc.id, amount=amount,
                      mode=mode, reference=(reference or "").strip() or None,
                      paid_on=paid_on or shop_today(), notes=notes, created_by_user_id=user.id)
    db.add(receipt)
    db.flush()
    log(db, user, "addPayment", doc.number, receipt=receipt.number, amount=amount, mode=mode)
    return receipt


def refund_receipt(db: Session, user: User, receipt_id: UUID, amount, reason: str) -> PaymentAdjustment:
    perms.check_owner(user)
    receipt = db.get(Receipt, receipt_id)
    if receipt is None:
        raise NotFound("Receipt not found.")
    reason = (reason or "").strip()
    if not reason:
        raise Invalid("Enter a reason for the refund.")
    amount = money(amount)
    done = sum((money(a.amount) for a in db.scalars(
        select(PaymentAdjustment).where(PaymentAdjustment.receipt_id == receipt.id))), Decimal(0))
    if amount <= 0 or amount > money(receipt.amount) - done:
        raise Invalid("Refund must be positive and not exceed the unrefunded receipt amount.")
    adj = PaymentAdjustment(receipt_id=receipt.id, document_id=receipt.document_id, amount=amount,
                            kind="REFUND", reason=reason, adjusted_on=shop_today(),
                            created_by_user_id=user.id)
    db.add(adj)
    log(db, user, "refund", receipt.number, amount=amount, reason=reason)
    return adj


def receipts_for(db: Session, document_id: UUID) -> list[dict]:
    rows = db.scalars(select(Receipt).where(Receipt.document_id == document_id)
                      .order_by(Receipt.paid_on, Receipt.number))
    return [serialize(r) for r in rows]


def serialize(r: Receipt) -> dict:
    return {"id": str(r.id), "number": r.number, "document_id": str(r.document_id),
            "amount": str(money(r.amount)), "mode": r.mode, "reference": r.reference,
            "paid_on": r.paid_on.isoformat(), "notes": r.notes}


def share_receipt_text(db: Session, receipt: Receipt, doc: Document) -> str:
    company = setting(db, "Company", "MadWits")
    paid = receipt.paid_on.strftime("%d/%m/%Y")
    ref = f" Reference: {receipt.reference}." if receipt.reference else ""
    return (f"Dear {doc.customer.name}, {company} payment receipt {receipt.number} "
            f"for bill {doc.number} | ₹{money(receipt.amount)} received via {receipt.mode} "
            f"on {paid}.{ref} Thank you.")
