"""Bills and quotations. Issued bills change only through revisions."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.dates import shop_today
from app.models import Customer, User
from app.models.erp import (
    CustomerCreditLimit,
    Department,
    DiscountApproval,
    Document,
    DocumentCancellation,
    DocumentItem,
    DocumentRevision,
    PaymentAdjustment,
    ProductionJob,
    ProductionJobEvent,
    Product,
    Receipt,
)
from app.services.erp import perms
from app.services.erp.common import (
    Conflict,
    Invalid,
    NotFound,
    active_user,
    log,
    money,
    next_number,
    resolve_customer,
    setting,
)
from app.services.erp.pricing import (
    LineInput,
    _dec,
    fingerprint,
    gross_amount,
    line_amount,
    size_label,
    validate_line,
)

CANCEL_TYPES = ("UNPAID_CANCELLATION", "REFUND_COMPLETED", "DUPLICATE_PAYMENT_ENTRY")
FLEX_HINT = re.compile(r"flex|vinyl|banner|standee", re.I)


# ---------- ledger ----------

def received(db: Session, document_id: UUID) -> Decimal:
    paid = db.scalar(select(func.coalesce(func.sum(Receipt.amount), 0))
                     .where(Receipt.document_id == document_id))
    back = db.scalar(select(func.coalesce(func.sum(PaymentAdjustment.amount), 0))
                     .where(PaymentAdjustment.document_id == document_id))
    return money(paid) - money(back)


def balance(db: Session, doc: Document) -> Decimal:
    if doc.status == "CANCELLED" or doc.doc_type != "BILL":
        return money(0)
    return money(doc.total) - received(db, doc.id)


def payment_status(total: Decimal, paid: Decimal) -> str:
    if paid <= 0:
        return "UNPAID"
    return "PAID" if paid >= total else "PARTIALLY_PAID"


# ---------- lines ----------

def _line_input(raw: dict) -> LineInput:
    return LineInput(
        description=str(raw.get("description") or "").strip(),
        quantity=_dec(raw.get("quantity"), "1"),
        rate=_dec(raw.get("rate")),
        unit=raw.get("unit") or "inch",
        rate_type=raw.get("rate_type") or "PIECE",
        width=_dec(raw["width"]) if raw.get("width") not in (None, "") else None,
        height=_dec(raw["height"]) if raw.get("height") not in (None, "") else None,
        discount=_dec(raw.get("discount")),
        design_charge=_dec(raw.get("design_charge")),
        size_text=raw.get("size_text"),
        material=raw.get("material"),
        finish=raw.get("finish"),
    )


def _apply_line(db: Session, item: DocumentItem, raw: dict) -> None:
    li = _line_input(raw)
    product = db.get(Product, raw["product_id"]) if raw.get("product_id") else None
    if product is None and li.description:
        product = db.scalar(select(Product).where(func.lower(Product.name) == li.description.lower()))
    validate_line(li, product.default_rate_type if product else None)
    item.description = li.description[:300]
    item.product_id = product.id if product else None
    item.size_text = size_label(li.width, li.height, li.unit, li.size_text)
    item.width, item.height = li.width, li.height
    item.unit, item.rate_type = li.unit, li.rate_type
    item.quantity, item.rate = li.quantity, li.rate
    item.discount, item.design_charge = money(li.discount), money(li.design_charge)
    item.material = (li.material or "").strip() or None
    item.finish = (li.finish or "").strip() or None
    item.needs_design = bool(raw.get("needs_design", True))
    item.target_department_id = raw.get("target_department_id") or None
    item.amount = line_amount(quantity=li.quantity, rate=li.rate, width=li.width,
                              height=li.height, unit=li.unit, rate_type=li.rate_type,
                              discount=li.discount)


def _recompute_total(doc: Document) -> Decimal:
    doc.total = sum((money(i.amount) + money(i.design_charge) for i in doc.items if not i.is_removed),
                    money(0))
    return doc.total


def _fingerprint_payload(phone: str, lines: list[dict]) -> list[dict]:
    keys = ("description", "quantity", "rate", "discount", "rate_type", "width", "height", "unit")
    return [{"phone": re.sub(r"\D", "", phone or "")}] + [
        {k: str(_dec(l.get(k)) if k in ("quantity", "rate", "discount", "width", "height")
                else (l.get(k) or "")) for k in keys}
        for l in lines
    ]


def _check_discount(db: Session, user: User, phone: str, lines: list[dict], doc_id=None) -> None:
    threshold = _dec(setting(db, "DiscountApprovalPercent", "0"))
    if threshold <= 0 or perms.is_owner(user):
        return
    needs = False
    for raw in lines:
        li = _line_input(raw)
        gross = gross_amount(li)
        if li.discount > 0 and (gross <= 0 or li.discount * 100 / gross > threshold):
            needs = True
    if not needs:
        return
    fp = fingerprint(_fingerprint_payload(phone, lines))
    approval = db.scalar(select(DiscountApproval).where(
        DiscountApproval.fingerprint == fp, DiscountApproval.status == "APPROVED",
        DiscountApproval.used_by_document_id.is_(None)).with_for_update())
    if approval is None:
        raise Conflict(f"Discount above {threshold}% needs owner approval. Request approval first.")
    approval.used_by_document_id = doc_id
    approval.status = "USED"


def request_discount(db: Session, user: User, phone: str, lines: list[dict]) -> DiscountApproval:
    fp = fingerprint(_fingerprint_payload(phone, lines))
    approval = DiscountApproval(requested_by_user_id=user.id, fingerprint=fp,
                                payload={"phone": phone, "lines": lines})
    db.add(approval)
    log(db, user, "requestDiscount", fp[:12])
    return approval


def decide_discount(db: Session, user: User, approval_id: UUID, approve: bool) -> DiscountApproval:
    perms.check_owner(user)
    a = db.get(DiscountApproval, approval_id)
    if a is None:
        raise NotFound("Approval request not found.")
    if a.status != "PENDING":
        raise Conflict("This request is already decided.")
    a.status = "APPROVED" if approve else "REJECTED"
    a.decided_by_user_id, a.decided_at = user.id, datetime.now(UTC)
    log(db, user, "decideDiscount", str(a.id), approve=approve)
    return a


def _credit_warning(db: Session, user: User, customer: Customer, new_total: Decimal) -> str | None:
    limit = db.get(CustomerCreditLimit, customer.id)
    if limit is None:
        return None
    outstanding = money(0)
    for doc in db.scalars(select(Document).where(Document.customer_id == customer.id,
                                                 Document.doc_type == "BILL",
                                                 Document.status == "ACTIVE")):
        outstanding += balance(db, doc)
    if outstanding + new_total <= money(limit.limit_amount):
        return None
    msg = (f"Credit limit ₹{limit.limit_amount} exceeded: outstanding ₹{outstanding} "
           f"+ this bill ₹{new_total}.")
    if setting(db, "CreditLimitMode", "WARN") == "BLOCK" and not perms.is_owner(user):
        raise Conflict(msg)
    return msg


def _departments(db: Session) -> dict[str, Department]:
    return {d.name: d for d in db.scalars(select(Department).where(Department.is_active.is_(True)))}


def _first_kind(depts: dict[str, Department], kind: str) -> Department:
    found = sorted((d for d in depts.values() if d.kind == kind), key=lambda d: d.sequence)
    if not found:
        raise Conflict(f"No active {kind} department is configured.")
    return found[0]


def _create_job(db: Session, doc: Document, item: DocumentItem, user: User, attributed: User,
                depts: dict[str, Department]) -> ProductionJob:
    target = db.get(Department, item.target_department_id) if item.target_department_id else None
    if target is None:
        name = "Flex & Vinyl" if FLEX_HINT.search(item.description) else "Digital Printing"
        target = depts.get(name) or _first_kind(depts, "IN_HOUSE")
        item.target_department_id = target.id
    if item.needs_design:
        dept, status = _first_kind(depts, "DESIGN"), "DESIGN_PENDING"
    else:
        dept, status = target, "QUEUED"
    job = ProductionJob(
        job_number=f"JOB-{doc.number}-{item.position}", document_id=doc.id,
        document_item_id=item.id, customer_id=doc.customer_id, department_id=dept.id,
        target_department_id=target.id, status=status, due_date=doc.delivery_date,
    )
    db.add(job)
    db.flush()
    db.add(ProductionJobEvent(job_id=job.id, event="created", to_status=status,
                              to_department_id=dept.id, operator_user_id=user.id,
                              attributed_user_id=attributed.id, detail={"bill": doc.number}))
    return job


# ---------- create ----------

def create_document(db: Session, user: User, data: dict) -> tuple[Document, list[str]]:
    doc_type = data["doc_type"]
    perms.check(user, "New Bill" if doc_type == "BILL" else "Quotation")
    lines = data.get("items") or []
    if not lines:
        raise Invalid("Add at least one item.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    customer = resolve_customer(db, customer_id=data.get("customer_id"), phone=data.get("phone"),
                                name=data.get("customer_name"), address=data.get("address"))
    doc = Document(
        number=next_number(db, "BILL" if doc_type == "BILL" else "QUOTATION"),
        doc_type=doc_type, status="ACTIVE", customer_id=customer.id,
        customer_address=customer.address, doc_date=data.get("doc_date") or shop_today(),
        delivery_date=data.get("delivery_date"), created_by_user_id=user.id,
        attributed_user_id=attributed.id, source_document_id=data.get("source_document_id"),
    )
    db.add(doc)
    db.flush()
    _check_discount(db, user, customer.phone, lines, doc.id)
    for pos, raw in enumerate(lines, start=1):
        item = DocumentItem(document_id=doc.id, position=pos)
        _apply_line(db, item, raw)
        doc.items.append(item)
    db.flush()
    _recompute_total(doc)
    warnings: list[str] = []
    if doc_type == "BILL":
        warn = _credit_warning(db, user, customer, money(doc.total))
        if warn:
            warnings.append(warn)
        depts = _departments(db)
        for item in doc.items:
            _create_job(db, doc, item, user, attributed, depts)
        advance = money(data.get("advance"))
        if advance > 0:
            from app.services.erp.payments import add_receipt
            add_receipt(db, user, doc, advance, data.get("advance_mode") or "CASH",
                        paid_on=doc.doc_date, skip_perm=True)
    log(db, user, "saveDocument", doc.number, total=doc.total, type=doc_type)
    return doc, warnings


def get_document(db: Session, doc_id: UUID, *, for_update: bool = False) -> Document:
    stmt = select(Document).where(Document.id == doc_id).options(
        selectinload(Document.items), selectinload(Document.customer))
    if for_update:
        stmt = stmt.with_for_update(of=Document)
    doc = db.scalar(stmt)
    if doc is None:
        raise NotFound("Document not found.")
    return doc


def _snapshot(doc: Document) -> dict:
    return {
        "total": str(doc.total),
        "delivery_date": str(doc.delivery_date) if doc.delivery_date else None,
        "items": [
            {"id": str(i.id), "position": i.position, "description": i.description,
             "quantity": str(i.quantity), "rate": str(i.rate), "rate_type": i.rate_type,
             "size": i.size_text, "discount": str(i.discount),
             "design_charge": str(i.design_charge), "amount": str(i.amount),
             "removed": i.is_removed}
            for i in doc.items
        ],
    }


# ---------- revise / cancel / convert ----------

def revise_document(db: Session, user: User, doc_id: UUID, data: dict) -> Document:
    doc = get_document(db, doc_id, for_update=True)
    perms.check(user, "Edit Bill" if doc.doc_type == "BILL" else "Quotation")
    if doc.status != "ACTIVE":
        raise Conflict("Cancelled documents cannot be revised.")
    reason = (data.get("reason") or "").strip()
    if not reason:
        raise Invalid("A reason is required to revise a document.")
    lines = data.get("items") or []
    if not lines:
        raise Invalid("Add at least one item.")
    _check_discount(db, user, doc.customer.phone, lines, doc.id)
    before = _snapshot(doc)
    old_total = money(doc.total)
    existing = {str(i.id): i for i in doc.items if not i.is_removed}
    kept: set[str] = set()
    attributed = active_user(db, data.get("attributed_user_id"), user)
    depts = _departments(db) if doc.doc_type == "BILL" else {}
    next_pos = max((i.position for i in doc.items), default=0) + 1
    for raw in lines:
        item_id = str(raw.get("id") or "")
        if item_id and item_id in existing:
            _apply_line(db, existing[item_id], raw)
            kept.add(item_id)
            continue
        item = DocumentItem(document_id=doc.id, position=next_pos)
        next_pos += 1
        _apply_line(db, item, raw)
        doc.items.append(item)
        db.flush()
        if doc.doc_type == "BILL":
            _create_job(db, doc, item, user, attributed, depts)
    for item_id, item in existing.items():
        if item_id in kept:
            continue
        job = db.scalar(select(ProductionJob).where(ProductionJob.document_item_id == item.id))
        if job and job.status == "DELIVERED":
            raise Conflict(f"{item.description!r} is already delivered and cannot be removed.")
        item.is_removed = True
        if job:
            _cancel_job(db, job, user, attributed, "line removed in revision")
    if "delivery_date" in data:
        doc.delivery_date = data["delivery_date"]
    new_total = _recompute_total(doc)
    if doc.doc_type == "BILL" and received(db, doc.id) > new_total:
        raise Conflict("The revised total is below the amount already received.")
    db.flush()
    db.add(DocumentRevision(document_id=doc.id, reason=reason, before_state=before,
                            after_state=_snapshot(doc), old_total=old_total,
                            new_total=new_total, created_by_user_id=user.id))
    log(db, user, "editBill", doc.number, old_total=old_total, new_total=new_total, reason=reason)
    return doc


def _cancel_job(db: Session, job: ProductionJob, user: User, attributed: User, note: str) -> None:
    if job.status in ("DELIVERED", "CANCELLED"):
        return
    db.add(ProductionJobEvent(job_id=job.id, event="cancelled", from_status=job.status,
                              to_status="CANCELLED", operator_user_id=user.id,
                              attributed_user_id=attributed.id, notes=note))
    job.status = "CANCELLED"


def cancel_document(db: Session, user: User, doc_id: UUID, reason: str, adjustment_type: str) -> Document:
    perms.check_owner(user)
    doc = get_document(db, doc_id, for_update=True)
    if doc.status != "ACTIVE":
        raise Conflict("Document is already cancelled.")
    reason = (reason or "").strip()
    if not reason:
        raise Invalid("Enter a reason for cancellation.")
    if adjustment_type not in CANCEL_TYPES:
        raise Invalid("Select a payment adjustment.")
    paid = received(db, doc.id) if doc.doc_type == "BILL" else money(0)
    if paid > 0 and adjustment_type == "UNPAID_CANCELLATION":
        raise Invalid("Money was received on this bill; choose refund or duplicate entry.")
    if paid <= 0:
        adjustment_type = "UNPAID_CANCELLATION"
    cancellation = DocumentCancellation(document_id=doc.id, reason=reason,
                                        adjustment_type=adjustment_type, reversed_amount=paid,
                                        created_by_user_id=user.id)
    db.add(cancellation)
    db.flush()
    if paid > 0:
        db.add(PaymentAdjustment(
            document_id=doc.id, cancellation_id=cancellation.id, amount=paid,
            kind="REFUND" if adjustment_type == "REFUND_COMPLETED" else "DUPLICATE_ENTRY",
            reason=reason, adjusted_on=shop_today(), created_by_user_id=user.id))
    for job in db.scalars(select(ProductionJob).where(ProductionJob.document_id == doc.id)):
        _cancel_job(db, job, user, user, "bill cancelled")
    doc.status = "CANCELLED"
    log(db, user, "cancelBill", doc.number, reason=reason, adjustment=adjustment_type, reversed=paid)
    return doc


def convert_quotation(db: Session, user: User, doc_id: UUID, data: dict) -> tuple[Document, list[str]]:
    quote = get_document(db, doc_id)
    if quote.doc_type != "QUOTATION" or quote.status != "ACTIVE":
        raise Conflict("Only an active quotation can be converted.")
    items = [
        {"description": i.description, "product_id": i.product_id, "size_text": i.size_text,
         "width": i.width, "height": i.height, "unit": i.unit, "rate_type": i.rate_type,
         "quantity": i.quantity, "rate": i.rate, "discount": i.discount,
         "design_charge": i.design_charge, "material": i.material, "finish": i.finish,
         "needs_design": True}
        for i in quote.items if not i.is_removed
    ]
    return create_document(db, user, {
        "doc_type": "BILL", "customer_id": quote.customer_id, "items": items,
        "delivery_date": data.get("delivery_date") or quote.delivery_date,
        "advance": data.get("advance"), "advance_mode": data.get("advance_mode"),
        "source_document_id": quote.id, "attributed_user_id": data.get("attributed_user_id"),
    })


# ---------- read ----------

def list_documents(db: Session, *, doc_type: str | None, status: str | None, q: str | None,
                   date_from: date | None, date_to: date | None, customer_id: UUID | None,
                   page: int, page_size: int) -> tuple[list[Document], int]:
    stmt = select(Document).join(Customer, Customer.id == Document.customer_id)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if status:
        stmt = stmt.where(Document.status == status)
    if customer_id:
        stmt = stmt.where(Document.customer_id == customer_id)
    if date_from:
        stmt = stmt.where(Document.doc_date >= date_from)
    if date_to:
        stmt = stmt.where(Document.doc_date <= date_to)
    if q and q.strip():
        term = q.strip()
        digits = re.sub(r"\D", "", term)
        cond = (Document.number.ilike(f"%{term}%")) | (Customer.name.ilike(f"%{term}%"))
        if len(digits) >= 3 and re.fullmatch(r"[\d +\-]+", term):
            cond = cond | func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits[-10:]}%")
        stmt = stmt.where(cond)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.options(selectinload(Document.customer))
                      .order_by(Document.doc_date.desc(), Document.number.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return list(rows), int(total or 0)


def serialize(db: Session, doc: Document, *, with_items: bool = False) -> dict:
    paid = received(db, doc.id) if doc.doc_type == "BILL" else money(0)
    out = {
        "id": str(doc.id), "number": doc.number, "doc_type": doc.doc_type, "status": doc.status,
        "customer_id": str(doc.customer_id), "customer_name": doc.customer.name,
        "customer_phone": doc.customer.phone, "customer_address": doc.customer_address,
        "doc_date": doc.doc_date.isoformat(),
        "delivery_date": doc.delivery_date.isoformat() if doc.delivery_date else None,
        "total": str(money(doc.total)), "received": str(paid),
        "balance": str(balance(db, doc)),
        "payment_status": payment_status(money(doc.total), paid) if doc.doc_type == "BILL" else None,
    }
    if with_items:
        out["items"] = [
            {"id": str(i.id), "position": i.position, "description": i.description,
             "product_id": str(i.product_id) if i.product_id else None, "size_text": i.size_text,
             "width": str(i.width) if i.width is not None else None,
             "height": str(i.height) if i.height is not None else None,
             "unit": i.unit, "rate_type": i.rate_type, "quantity": str(i.quantity),
             "rate": str(i.rate), "discount": str(i.discount),
             "design_charge": str(i.design_charge), "material": i.material, "finish": i.finish,
             "needs_design": i.needs_design,
             "target_department_id": str(i.target_department_id) if i.target_department_id else None,
             "amount": str(i.amount)}
            for i in doc.items if not i.is_removed
        ]
    return out


def share_text(db: Session, doc: Document) -> str:
    company = setting(db, "Company", "MadWits")
    if doc.doc_type == "QUOTATION":
        return (f"Dear {doc.customer.name}, {company} quotation {doc.number} | "
                f"Total ₹{money(doc.total)}. Please find your quotation attached.")
    delivery = doc.delivery_date.strftime("%d/%m/%Y") if doc.delivery_date else "-"
    return (f"Dear {doc.customer.name}, {company} bill {doc.number} | Total ₹{money(doc.total)} | "
            f"Balance ₹{balance(db, doc)} | Delivery {delivery}. Please find your bill attached.")
