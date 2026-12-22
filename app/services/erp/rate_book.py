"""In-house and outsource rate books. Price diary only — not purchases or bills."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from app.core.dates import shop_today
from app.models import User
from app.models.erp import RATE_BOOKS, RateBookEntry
from app.services.erp.common import Invalid, NotFound, log, money


def public(row: RateBookEntry) -> dict:
    return {
        "id": str(row.id),
        "book": row.book,
        "product": row.product,
        "description": row.description,
        "supplier": row.supplier,
        "quantity": format(row.quantity.normalize(), "f"),
        "purchase_rate": str(row.purchase_rate),
        "selling_rate": str(row.selling_rate),
        "rate_date": row.rate_date.isoformat(),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _book(value: str | None) -> str:
    book = (value or "").strip().upper()
    if book not in RATE_BOOKS:
        raise Invalid("Choose the in-house or outsource rate book.")
    return book


def _text(value: str | None, field: str, limit: int) -> str:
    text = (value or "").strip()
    if not text or len(text) > limit:
        raise Invalid(f"{field} is required.")
    return text


def _quantity(value) -> Decimal:
    qty = Decimal(str(value or "0"))
    if qty <= 0:
        raise Invalid("Quantity must be positive.")
    return qty


def _amount(value, field: str) -> Decimal:
    amount = money(value)
    if amount < 0:
        raise Invalid(f"{field} cannot be negative.")
    return amount


def _fields(body: dict) -> dict:
    return {
        "product": _text(body.get("product"), "Product name", 150),
        "description": _text(body.get("description"), "Description", 2000),
        "supplier": _text(body.get("supplier"), "Supplier", 150),
        "quantity": _quantity(body.get("quantity")),
        "purchase_rate": _amount(body.get("purchase_rate"), "Purchase rate"),
        "selling_rate": _amount(body.get("selling_rate"), "Selling rate"),
        "rate_date": body.get("rate_date") or shop_today(),
    }


def _active(db: Session, rate_id: UUID) -> RateBookEntry:
    row = db.get(RateBookEntry, rate_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Rate not found.")
    return row


def list_rates(db: Session, book: str, q: str | None = None) -> list[dict]:
    chosen = _book(book)
    stmt = select(RateBookEntry).where(
        RateBookEntry.book == chosen,
        RateBookEntry.deleted_at.is_(None),
    )
    needle = (q or "").strip()
    if needle:
        qty = cast(RateBookEntry.quantity, String)
        for part in needle.split():
            term = f"%{part}%"
            stmt = stmt.where(
                or_(
                    RateBookEntry.product.ilike(term),
                    RateBookEntry.description.ilike(term),
                    RateBookEntry.supplier.ilike(term),
                    qty.ilike(term),
                )
            )
    rows = db.scalars(
        stmt.order_by(RateBookEntry.rate_date.desc(), RateBookEntry.created_at.desc()).limit(1000)
    )
    return [public(row) for row in rows]


def create_rate(db: Session, user: User, body: dict) -> dict:
    row = RateBookEntry(book=_book(body.get("book")), created_by_user_id=user.id, **_fields(body))
    db.add(row)
    log(db, user, "addRateBook", row.product[:80], book=row.book)
    db.commit()
    db.refresh(row)
    return public(row)


def update_rate(db: Session, user: User, rate_id: UUID, body: dict) -> dict:
    row = _active(db, rate_id)
    for key, value in _fields(body).items():
        setattr(row, key, value)
    log(db, user, "editRateBook", row.product[:80], book=row.book)
    db.commit()
    db.refresh(row)
    return public(row)


def delete_rate(db: Session, user: User, rate_id: UUID) -> None:
    row = _active(db, rate_id)
    row.deleted_at = datetime.now(timezone.utc)
    log(db, user, "deleteRateBook", row.product[:80], book=row.book)
    db.commit()
