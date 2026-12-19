"""Shared v2 helpers: errors, numbering, settings, activity log, customers."""

from __future__ import annotations

import re
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.money import as_money
from app.models import Customer, User
from app.models.erp import ActivityLog, NumberSequence, Setting


class ErpError(Exception):
    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFound(ErpError):
    status_code = 404


class Conflict(ErpError):
    status_code = 409


class Forbidden(ErpError):
    status_code = 403


class Invalid(ErpError):
    status_code = 422


def money(value) -> Decimal:
    if value is None or value == "":
        return as_money(0)
    return as_money(Decimal(str(value)))


def next_number(db: Session, scope: str) -> str:
    """Allocate inside the caller's transaction; the row lock serialises writers."""
    seq = db.execute(
        select(NumberSequence).where(NumberSequence.scope == scope).with_for_update()
    ).scalar_one()
    value = seq.next_value
    seq.next_value = value + 1
    db.flush()
    return f"{seq.prefix}{value:0{seq.pad}d}"


def get_settings_map(db: Session) -> dict[str, str]:
    return {s.key: s.value for s in db.scalars(select(Setting))}


def setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row and row.value != "" else default


def log(db: Session, user: User | None, action: str, reference: str | None = None, **detail) -> None:
    db.add(
        ActivityLog(
            user_id=user.id if user else None,
            username=user.username if user else detail.pop("username", None),
            role=user.role if user else None,
            action=action,
            reference=(reference or "")[:80] or None,
            detail={k: (str(v) if isinstance(v, (Decimal, UUID)) else v) for k, v in detail.items()},
        )
    )


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def require_customer_name(name: str | None) -> str:
    clean = (name or "").strip()
    if not clean:
        raise Invalid("Customer name is required.")
    return clean


def require_mobile(phone: str | None) -> str:
    raw = (phone or "").strip()
    digits = normalize_phone(raw)
    if len(digits) != 10 or digits[0] not in "6789":
        raise Invalid("Enter a valid 10-digit mobile number.")
    return raw


def resolve_customer(
    db: Session,
    *,
    customer_id: UUID | None,
    phone: str | None,
    name: str | None,
    address: str | None,
) -> Customer:
    if customer_id:
        customer = db.get(Customer, customer_id)
        if customer is None or not customer.is_active:
            raise NotFound("Customer not found.")
    else:
        phone_clean = require_mobile(phone)
        name_clean = require_customer_name(name)
        digits = normalize_phone(phone_clean)
        candidates = db.scalars(
            select(Customer).where(
                Customer.is_active.is_(True),
                func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits}"),
            )
        ).all()
        customer = next(
            (c for c in candidates if c.name.strip().lower() == name_clean.lower()), None
        ) or (candidates[0] if len(candidates) == 1 and digits else None)
        if customer is None:
            customer = Customer(name=name_clean, phone=phone_clean)
            db.add(customer)
            db.flush()
    if address is not None and address.strip() and address.strip() != (customer.address or ""):
        customer.address = address.strip()
    return customer


def active_user(db: Session, user_id: UUID | None, fallback: User) -> User:
    if user_id is None or user_id == fallback.id:
        return fallback
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise NotFound("Attributed user not found.")
    if not user.is_active:
        raise Invalid("Attributed user is inactive.")
    return user
