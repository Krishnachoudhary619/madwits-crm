"""Vyapari khata: a private job/payment book, not bills or receipts."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.models.erp import KhataEntry, KhataParty
from app.services.erp import perms
from app.services.erp.common import Conflict, Invalid, NotFound, log, money, normalize_phone, require_customer_name, require_mobile, setting
from app.services.erp.payments import MODES
from app.core.dates import shop_today


def _party(db: Session, party_id: UUID) -> KhataParty:
    party = db.get(KhataParty, party_id)
    if party is None or not party.is_active:
        raise NotFound("Vyapari account not found.")
    return party


def _public_party(party: KhataParty) -> dict:
    return {
        "id": str(party.id), "name": party.name, "phone": party.phone,
        "address": party.address, "business_name": party.business_name,
    }


def search_parties(
    db: Session,
    q: str | None,
    page: int,
    page_size: int,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: str | None = None,
) -> dict:
    """List active vyapari with work, received and pending totals. Empty search returns everyone."""
    totals = select(
        KhataEntry.party_id,
        func.coalesce(func.sum(case((KhataEntry.kind == "JOB", KhataEntry.amount), else_=0)), 0).label("work"),
        func.coalesce(func.sum(case((KhataEntry.kind == "PAYMENT", KhataEntry.amount), else_=0)), 0).label("received"),
    )
    if date_from:
        totals = totals.where(KhataEntry.entry_date >= date_from)
    if date_to:
        totals = totals.where(KhataEntry.entry_date <= date_to)
    totals = totals.group_by(KhataEntry.party_id).subquery()
    work = func.coalesce(totals.c.work, 0)
    received = func.coalesce(totals.c.received, 0)
    outstanding = work - received
    stmt = (
        select(KhataParty, work.label("work"), received.label("received"), outstanding.label("outstanding"))
        .outerjoin(totals, totals.c.party_id == KhataParty.id)
        .where(KhataParty.is_active.is_(True))
    )
    if q and q.strip():
        term = q.strip()
        digits = normalize_phone(term)
        conds = [KhataParty.name.ilike(f"%{term}%")]
        if len(digits) >= 3:
            conds.append(func.regexp_replace(KhataParty.phone, r"\D", "", "g").like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    order = {
        "name": KhataParty.name.asc(),
        "received": received.desc(),
        "work": work.desc(),
        "outstanding": outstanding.desc(),
    }.get((sort or "outstanding").strip().lower(), outstanding.desc())
    filtered = stmt.order_by(None).subquery()
    total = db.scalar(select(func.count()).select_from(filtered))
    sum_outstanding, sum_received = db.execute(
        select(
            func.coalesce(func.sum(filtered.c.outstanding), 0),
            func.coalesce(func.sum(filtered.c.received), 0),
        )
    ).one()
    rows = db.execute(
        stmt.order_by(order, KhataParty.name.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [
            {
                **_public_party(party),
                "total_work": str(money(work_amt)),
                "total_received": str(money(received_amt)),
                "outstanding": str(money(pending)),
            }
            for party, work_amt, received_amt, pending in rows
        ],
        "total": int(total or 0),
        "page": page,
        "page_size": page_size,
        "outstanding_total": str(money(sum_outstanding)),
        "received_total": str(money(sum_received)),
    }


def create_party(db: Session, user, *, name: str, phone: str, address: str | None = None,
                 business_name: str | None = None) -> dict:
    perms.check(user, "Customer Search", "New Bill")
    party = KhataParty(
        name=require_customer_name(name), phone=require_mobile(phone),
        address=(address or "").strip() or None,
        business_name=(business_name or "").strip() or None,
    )
    db.add(party)
    db.flush()
    log(db, user, "saveKhataParty", party.phone)
    return _public_party(party)


def update_party(db: Session, user, party_id: UUID, *, name: str, phone: str,
                 address: str | None = None, business_name: str | None = None) -> dict:
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    party = _party(db, party_id)
    party.name = require_customer_name(name)
    party.phone = require_mobile(phone)
    party.address = (address or "").strip() or None
    party.business_name = (business_name or "").strip() or None
    log(db, user, "saveKhataParty", party.phone)
    return _public_party(party)


def _qty(value) -> Decimal:
    quantity = Decimal(str(value or 0))
    if quantity <= 0:
        raise Invalid("Enter job name, quantity and rate.")
    return quantity


def _job_amount(qty, rate) -> Decimal:
    unit = money(rate or 0)
    if unit < 0:
        raise Invalid("Enter job name, quantity and rate.")
    return money(_qty(qty) * unit)


def add_entry(db: Session, user, party_id: UUID, body: dict) -> dict:
    party = _party(db, party_id)
    kind = (body.get("kind") or "").strip().upper()
    when = body.get("date") or shop_today()
    if kind == "JOB":
        perms.check(user, "New Bill")
        name = (body.get("name") or "").strip()
        if not name:
            raise Invalid("Enter job name, quantity and rate.")
        qty = _qty(body.get("qty") or body.get("quantity"))
        amount = _job_amount(qty, body.get("rate"))
        row = KhataEntry(
            party_id=party.id, kind="JOB", entry_date=when, name=name,
            description=(body.get("description") or "").strip() or None,
            quantity=qty, rate=money(body.get("rate") or 0), amount=amount, mode=None,
            created_by_user_id=user.id,
        )
    elif kind == "PAYMENT":
        perms.check(user, "Payments")
        amount = money(body.get("amount") or 0)
        if amount <= 0:
            raise Invalid("Enter a payment amount.")
        outstanding = money(statement(db, party.id, None, None)["outstanding"])
        if amount > outstanding:
            raise Conflict(f"Amount exceeds the outstanding of ₹{outstanding}.")
        if outstanding <= 0:
            raise Conflict("This account has no outstanding balance.")
        mode = (body.get("mode") or "CASH").strip().upper()
        if mode not in MODES:
            raise Invalid("Select a payment mode.")
        row = KhataEntry(
            party_id=party.id, kind="PAYMENT", entry_date=when, name="Payment received",
            description=(body.get("description") or body.get("notes") or "").strip() or mode,
            quantity=None, rate=None, amount=amount, mode=mode,
            created_by_user_id=user.id,
        )
    else:
        raise Invalid("Choose a job or a payment.")
    db.add(row)
    db.flush()
    log(db, user, "saveKhataEntry", party.phone, kind=kind, amount=str(row.amount))
    return serialize_entry(row)


def update_entry(db: Session, user, entry_id: UUID, body: dict) -> dict:
    perms.check(user, "Edit Bill", "New Bill")
    row = db.get(KhataEntry, entry_id)
    if row is None:
        raise NotFound("Khata entry not found.")
    if row.kind != "JOB":
        raise Invalid("Only job entries can be edited.")
    name = (body.get("name") or "").strip()
    if not name:
        raise Invalid("Enter job name, quantity and rate.")
    row.name = name
    row.description = (body.get("description") or "").strip() or None
    row.quantity = _qty(body.get("qty") or body.get("quantity"))
    row.rate = money(body.get("rate") or 0)
    row.amount = _job_amount(row.quantity, row.rate)
    if body.get("date"):
        row.entry_date = body["date"]
    log(db, user, "saveKhataEntry", str(row.party_id), kind="JOB", amount=str(row.amount))
    return serialize_entry(row)


def serialize_entry(row: KhataEntry, *, balance: str | None = None) -> dict:
    job = row.kind == "JOB"
    out = {
        "id": str(row.id), "kind": row.kind, "date": row.entry_date.isoformat(),
        "name": row.name, "description": row.description or "",
        "qty": str(row.quantity) if row.quantity is not None else None,
        "rate": str(money(row.rate)) if row.rate is not None else None,
        "udhari": str(money(row.amount)) if job else None,
        "jama": str(money(row.amount)) if not job else None,
        "document_id": None, "document_item_id": None, "receipt_id": None, "number": None,
    }
    if balance is not None:
        out["balance"] = balance
    return out


def statement(db: Session, party_id: UUID, date_from: date | None, date_to: date | None) -> dict:
    party = _party(db, party_id)
    rows = db.scalars(
        select(KhataEntry).where(KhataEntry.party_id == party.id)
        .order_by(KhataEntry.entry_date, KhataEntry.kind, KhataEntry.created_at)
    ).all()
    opening = money(0)
    visible: list[KhataEntry] = []
    for row in rows:
        d = row.entry_date.isoformat()
        signed = money(row.amount) if row.kind == "JOB" else -money(row.amount)
        if date_from and d < date_from.isoformat():
            opening += signed
            continue
        if date_to and d > date_to.isoformat():
            continue
        visible.append(row)
    running = opening
    items = []
    work = money(0)
    received = money(0)
    for row in visible:
        signed = money(row.amount) if row.kind == "JOB" else -money(row.amount)
        running += signed
        if row.kind == "JOB":
            work += money(row.amount)
        else:
            received += money(row.amount)
        items.append(serialize_entry(row, balance=str(money(running))))
    lifetime_work = sum((money(r.amount) for r in rows if r.kind == "JOB"), money(0))
    lifetime_paid = sum((money(r.amount) for r in rows if r.kind == "PAYMENT"), money(0))
    jobs = sorted({r.name for r in rows if r.kind == "JOB"})
    return {
        "customer": _public_party(party),
        "total_work": str(money(lifetime_work)),
        "total_received": str(money(lifetime_paid)),
        "outstanding": str(money(lifetime_work - lifetime_paid)),
        "opening": str(opening),
        "period_work": str(work),
        "period_received": str(received),
        "closing": str(money(running)),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "job_names": jobs,
        "items": items,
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

