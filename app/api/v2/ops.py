"""Dashboard, reports, enquiries, pricing history, expenses, purchases, trader work."""


from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v2.common import Body, Page, paged
from app.core.dates import shop_today
from app.db.session import get_db
from app.models import Customer, User
from app.models.erp import (
    CustomerSpecialRate,
    Document,
    DocumentItem,
    Enquiry,
    Expense,
    Product,
    Purchase,
    PurchaseRate,
    QuoteFollowup,
    Trader,
    TraderRate,
    TraderWork,
    Vendor,
)
from app.services.erp import perms
from app.services.erp import rate_book as rates
from app.services.erp import reports as rep
from app.services.erp.common import (
    Invalid,
    NotFound,
    active_user,
    log,
    money,
    next_number,
    normalize_phone,
    require_customer_name,
    require_mobile,
    resolve_customer,
)
from app.services.erp.pricing import spec_key

router = APIRouter()


def _period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    today = shop_today()
    return date_from or today.replace(day=1), date_to or today


# ---------- dashboard & reports ----------

@router.get("/dashboard/summary")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Dashboard", "Pending Work")
    data = rep.dashboard(db)
    if not perms.has(user, "Dashboard"):
        data["tiles"] = None
        data["week"] = data["months"] = []
    return data


@router.get("/reports/monthly")
def monthly(date_from: date | None = None, date_to: date | None = None, db: Session = Depends(get_db),
            _: User = Depends(perms.require("Reports"))):
    return rep.monthly(db, *_period(date_from, date_to))


@router.get("/reports/collections-by-mode")
def collections(date_from: date | None = None, date_to: date | None = None, db: Session = Depends(get_db),
                _: User = Depends(perms.require("Reports", "Payments"))):
    return rep.collections_by_mode(db, *_period(date_from, date_to))


@router.get("/reports/outstanding-ageing")
def ageing(p: Page = Depends(), db: Session = Depends(get_db),
           _: User = Depends(perms.require("Reports", "Payments"))):
    return rep.outstanding_ageing(db, p.page, p.page_size)


@router.get("/reports/top-customers")
def top_customers(date_from: date | None = None, date_to: date | None = None,
                  db: Session = Depends(get_db), _: User = Depends(perms.require("Reports"))):
    start, end = _period(date_from, date_to)
    return rep.top_customers(db, start, end)


@router.get("/reports/inactive-customers")
def inactive(days: int = Query(90, ge=1, le=3650), db: Session = Depends(get_db),
             _: User = Depends(perms.require("Reports"))):
    return rep.inactive_customers(db, days)


@router.get("/reports/cancellations")
def cancellations(date_from: date | None = None, date_to: date | None = None,
                  db: Session = Depends(get_db), _: User = Depends(perms.require("Cancellation Report"))):
    return rep.cancellations(db, *_period(date_from, date_to))


@router.get("/reports/staff-activity")
def staff_activity(date_from: date | None = None, date_to: date | None = None, p: Page = Depends(),
                   db: Session = Depends(get_db), _: User = Depends(perms.require_owner)):
    start, end = _period(date_from, date_to)
    return rep.staff_activity(db, start, end, p.page, p.page_size)


# ---------- pricing history ----------

class SpecIn(Body):
    description: str
    customer_id: UUID | None = None
    size_text: str | None = None
    width: Decimal | None = None
    height: Decimal | None = None
    unit: str = "inch"
    rate_type: str = "PIECE"
    quantity: Decimal | None = None
    material: str | None = None
    finish: str | None = None


@router.post("/pricing/history")
def price_history(body: SpecIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "New Bill", "Quotation", "Edit Bill")
    desc = body.description.strip()
    if len(desc) < 2:
        return {"matches": [], "product": None, "special_rate": None}
    spec = body.model_dump()
    spec.pop("customer_id")
    target = spec_key(**spec)
    rows = db.execute(
        select(DocumentItem, Document.number, Document.doc_date, Document.doc_type, Customer.name)
        .join(Document, Document.id == DocumentItem.document_id)
        .join(Customer, Customer.id == Document.customer_id)
        .where(func.lower(DocumentItem.description) == desc.lower(), DocumentItem.is_removed.is_(False),
               Document.status == "ACTIVE")
        .order_by(Document.doc_date.desc()).limit(200)).all()
    matches = []
    for item, number, doc_date, doc_type, name in rows:
        key = spec_key(description=item.description, size_text=item.size_text, width=item.width,
                       height=item.height, unit=item.unit, rate_type=item.rate_type,
                       quantity=item.quantity, material=item.material, finish=item.finish)
        matches.append({"exact": key == target, "number": number, "doc_type": doc_type,
                        "doc_date": doc_date.isoformat(), "customer_name": name,
                        "size_text": item.size_text, "quantity": str(item.quantity),
                        "rate": str(item.rate), "rate_type": item.rate_type, "unit": item.unit,
                        "material": item.material, "finish": item.finish})
    matches = sorted(matches, key=lambda m: not m["exact"])[:50]
    product = db.scalar(select(Product).where(func.lower(Product.name) == desc.lower()))
    special = None
    if body.customer_id:
        row = db.scalar(select(CustomerSpecialRate).where(
            CustomerSpecialRate.customer_id == body.customer_id,
            CustomerSpecialRate.spec_key == spec_key(**{**spec, "include_qty": False})))
        special = str(row.rate) if row else None
    return {"matches": matches, "special_rate": special,
            "product": {"id": str(product.id), "default_rate": str(product.default_rate),
                        "default_rate_type": product.default_rate_type} if product else None}


# ---------- enquiries ----------

class EnquiryIn(Body):
    customer_name: str
    phone: str
    product: str
    specification: str | None = None
    quantity: Decimal = Decimal(1)
    committed_rate: Decimal | None = None
    follow_up_date: date | None = None
    note: str | None = None
    attributed_user_id: UUID | None = None


class EnquiryStatusIn(Body):
    status: str
    follow_up_date: date | None = None
    note: str | None = None


def _enq(e: Enquiry) -> dict:
    return {"id": str(e.id), "number": e.number, "customer_name": e.customer_name, "phone": e.phone,
            "product": e.product, "specification": e.specification, "quantity": str(e.quantity),
            "committed_rate": str(e.committed_rate) if e.committed_rate is not None else None,
            "status": e.status, "follow_up_date": e.follow_up_date.isoformat() if e.follow_up_date else None,
            "note": e.note, "converted_document_id": str(e.converted_document_id) if e.converted_document_id else None,
            "created_at": e.created_at.isoformat()}


@router.get("/enquiries")
def list_enquiries(status: str | None = None, due: bool = False, q: str | None = None,
                   p: Page = Depends(), db: Session = Depends(get_db),
                   _: User = Depends(perms.require("Quotation", "New Bill"))):
    stmt = select(Enquiry)
    if status:
        stmt = stmt.where(Enquiry.status == status)
    if due:
        stmt = stmt.where(Enquiry.follow_up_date <= shop_today(),
                          Enquiry.status.notin_(("ORDER_CONFIRMED", "ORDER_LOST")))
    if q:
        stmt = stmt.where(Enquiry.customer_name.ilike(f"%{q}%") | Enquiry.phone.ilike(f"%{q}%")
                          | Enquiry.product.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Enquiry.created_at.desc())
                      .offset((p.page - 1) * p.page_size).limit(p.page_size))
    return paged([_enq(e) for e in rows], int(total or 0), p)


@router.post("/enquiries", status_code=201)
def create_enquiry(body: EnquiryIn, db: Session = Depends(get_db),
                   user: User = Depends(perms.require("Quotation", "New Bill"))):
    name = require_customer_name(body.customer_name)
    phone = require_mobile(body.phone)
    if not body.product.strip():
        raise Invalid("Name, mobile and product are required.")
    attributed = active_user(db, body.attributed_user_id, user)
    e = Enquiry(number=next_number(db, "ENQUIRY"), customer_name=name,
                phone=phone, product=body.product.strip(), specification=body.specification,
                quantity=body.quantity, committed_rate=body.committed_rate, status="NEW_ENQUIRY",
                follow_up_date=body.follow_up_date, note=body.note, created_by_user_id=user.id,
                attributed_user_id=attributed.id)
    db.add(e)
    log(db, user, "saveEnquiry", e.number)
    db.commit()
    return _enq(e)


@router.post("/enquiries/{enquiry_id}/status")
def enquiry_status(enquiry_id: UUID, body: EnquiryStatusIn, db: Session = Depends(get_db),
                   user: User = Depends(perms.require("Quotation", "New Bill"))):
    e = db.get(Enquiry, enquiry_id)
    if e is None:
        raise NotFound("Enquiry not found.")
    e.status = body.status
    if body.follow_up_date is not None:
        e.follow_up_date = body.follow_up_date
    if body.note:
        e.note = body.note
    log(db, user, "enquiryStatus", e.number, status=body.status)
    db.commit()
    return _enq(e)


@router.post("/enquiries/{enquiry_id}/convert", status_code=201)
def convert_enquiry(enquiry_id: UUID, db: Session = Depends(get_db),
                    user: User = Depends(perms.require("Quotation"))):
    from app.services.erp.documents import create_document, serialize

    e = db.get(Enquiry, enquiry_id)
    if e is None:
        raise NotFound("Enquiry not found.")
    if e.converted_document_id:
        raise Invalid("Enquiry is already converted.")
    doc, _ = create_document(db, user, {
        "doc_type": "QUOTATION", "customer_name": e.customer_name, "phone": e.phone,
        "items": [{"description": e.product, "quantity": e.quantity, "rate": e.committed_rate or 0,
                   "material": e.specification}]})
    e.converted_document_id = doc.id
    e.customer_id = doc.customer_id
    e.status = "ORDER_CONFIRMED"
    db.commit()
    return serialize(db, doc)


# ---------- quote follow-ups ----------

class FollowupIn(Body):
    document_id: UUID
    next_date: date | None = None
    notes: str | None = None
    status: str = "OPEN"


@router.get("/quote-followups")
def followups(db: Session = Depends(get_db), _: User = Depends(perms.require("Quotation"))):
    rows = db.execute(select(QuoteFollowup, Document.number, Customer.name, Customer.phone, Document.total)
                      .join(Document, Document.id == QuoteFollowup.document_id)
                      .join(Customer, Customer.id == Document.customer_id)
                      .order_by(QuoteFollowup.next_date.asc().nulls_last()).limit(200)).all()
    return [{"id": str(f.id), "document_id": str(f.document_id), "number": n, "customer_name": c,
             "phone": ph, "total": str(t), "next_date": f.next_date.isoformat() if f.next_date else None,
             "notes": f.notes, "status": f.status} for f, n, c, ph, t in rows]


@router.post("/quote-followups", status_code=201)
def add_followup(body: FollowupIn, db: Session = Depends(get_db),
                 user: User = Depends(perms.require("Quotation"))):
    f = QuoteFollowup(document_id=body.document_id, next_date=body.next_date, notes=body.notes,
                      status=body.status, created_by_user_id=user.id)
    db.add(f)
    log(db, user, "quoteFollowup", str(body.document_id))
    db.commit()
    return {"id": str(f.id)}


# ---------- expenses / purchases / rates / trader work ----------

class ExpenseIn(Body):
    spent_on: date | None = None
    description: str
    amount: Decimal


class PurchaseIn(Body):
    purchased_on: date | None = None
    vendor_id: UUID
    description: str
    amount: Decimal


class PurchaseRateIn(Body):
    vendor_id: UUID
    material: str
    unit: str
    quantity: Decimal
    unit_rate: Decimal
    rated_on: date | None = None


class TraderWorkIn(Body):
    work_date: date | None = None
    trader_id: UUID
    product: str
    quantity: Decimal
    department_id: UUID | None = None


class RateBookIn(Body):
    book: str | None = None
    product: str
    description: str
    supplier: str
    quantity: Decimal
    purchase_rate: Decimal
    selling_rate: Decimal
    rate_date: date | None = None


def _range(stmt, col, date_from, date_to):
    if date_from:
        stmt = stmt.where(col >= date_from)
    if date_to:
        stmt = stmt.where(col <= date_to)
    return stmt


@router.get("/expenses")
def list_expenses(date_from: date | None = None, date_to: date | None = None, p: Page = Depends(),
                  db: Session = Depends(get_db), _: User = Depends(perms.require("Expenses"))):
    stmt = _range(select(Expense), Expense.spent_on, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    amount = db.scalar(select(func.coalesce(func.sum(stmt.subquery().c.amount), 0)))
    rows = db.scalars(stmt.order_by(Expense.spent_on.desc()).offset((p.page - 1) * p.page_size).limit(p.page_size))
    out = paged([{"id": str(e.id), "spent_on": e.spent_on.isoformat(), "description": e.description,
                  "amount": str(e.amount)} for e in rows], int(total or 0), p)
    out["sum"] = str(money(amount))
    return out


@router.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, db: Session = Depends(get_db), user: User = Depends(perms.require("Expenses"))):
    if body.amount <= 0 or not body.description.strip():
        raise Invalid("Description and a positive amount are required.")
    e = Expense(spent_on=body.spent_on or shop_today(), description=body.description.strip(),
                amount=money(body.amount), created_by_user_id=user.id)
    db.add(e)
    log(db, user, "addExpense", body.description[:80], amount=body.amount)
    db.commit()
    return {"id": str(e.id)}


@router.get("/purchases")
def list_purchases(date_from: date | None = None, date_to: date | None = None, q: str | None = None,
                   p: Page = Depends(), db: Session = Depends(get_db),
                   _: User = Depends(perms.require("Purchases"))):
    stmt = _range(select(Purchase, Vendor.name).join(Vendor, Vendor.id == Purchase.vendor_id),
                  Purchase.purchased_on, date_from, date_to)
    if q:
        stmt = stmt.where(Purchase.description.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Purchase.purchased_on.desc())
                      .offset((p.page - 1) * p.page_size).limit(p.page_size)).all()
    return paged([{"id": str(x.id), "purchased_on": x.purchased_on.isoformat(), "vendor": v,
                   "description": x.description, "amount": str(x.amount)} for x, v in rows], int(total or 0), p)


@router.post("/purchases", status_code=201)
def add_purchase(body: PurchaseIn, db: Session = Depends(get_db), user: User = Depends(perms.require("Purchases"))):
    if body.amount <= 0 or not body.description.strip():
        raise Invalid("Description and a positive amount are required.")
    x = Purchase(purchased_on=body.purchased_on or shop_today(), vendor_id=body.vendor_id,
                 description=body.description.strip(), amount=money(body.amount), created_by_user_id=user.id)
    db.add(x)
    log(db, user, "addPurchase", body.description[:80], amount=body.amount)
    db.commit()
    return {"id": str(x.id)}


@router.get("/purchase-rates")
def list_purchase_rates(material: str | None = None, db: Session = Depends(get_db),
                        _: User = Depends(perms.require("Purchases"))):
    stmt = select(PurchaseRate, Vendor.name).join(Vendor, Vendor.id == PurchaseRate.vendor_id)
    if material:
        stmt = stmt.where(PurchaseRate.material.ilike(f"%{material}%"))
    rows = db.execute(stmt.order_by(PurchaseRate.material, PurchaseRate.unit_rate).limit(200)).all()
    return [{"id": str(r.id), "vendor": v, "material": r.material, "unit": r.unit,
             "quantity": str(r.quantity), "unit_rate": str(r.unit_rate), "rated_on": r.rated_on.isoformat()}
            for r, v in rows]


@router.post("/purchase-rates", status_code=201)
def add_purchase_rate(body: PurchaseRateIn, db: Session = Depends(get_db),
                      user: User = Depends(perms.require("Purchases"))):
    if body.unit_rate <= 0 or body.quantity <= 0:
        raise Invalid("Quantity and unit rate must be positive.")
    r = PurchaseRate(vendor_id=body.vendor_id, material=body.material.strip(), unit=body.unit.strip(),
                     quantity=body.quantity, unit_rate=body.unit_rate, rated_on=body.rated_on or shop_today())
    db.add(r)
    log(db, user, "addPurchaseRate", body.material[:80])
    db.commit()
    return {"id": str(r.id)}


@router.get("/rate-book")
def list_rate_book(book: str, q: str | None = None, db: Session = Depends(get_db),
                   _: User = Depends(perms.require("Purchases"))):
    return {"items": rates.list_rates(db, book, q)}


@router.post("/rate-book", status_code=201)
def add_rate_book(body: RateBookIn, db: Session = Depends(get_db),
                  user: User = Depends(perms.require("Purchases"))):
    return rates.create_rate(db, user, body.data())


@router.patch("/rate-book/{rate_id}")
def patch_rate_book(rate_id: UUID, body: RateBookIn, db: Session = Depends(get_db),
                    user: User = Depends(perms.require("Purchases"))):
    return rates.update_rate(db, user, rate_id, body.data())


@router.delete("/rate-book/{rate_id}")
def remove_rate_book(rate_id: UUID, db: Session = Depends(get_db),
                     user: User = Depends(perms.require("Purchases"))):
    rates.delete_rate(db, user, rate_id)
    return {"ok": True}


@router.get("/trader-work")
def list_trader_work(trader_id: UUID | None = None, status: str | None = None, p: Page = Depends(),
                     db: Session = Depends(get_db), _: User = Depends(perms.require("Purchases"))):
    stmt = select(TraderWork, Trader.name).join(Trader, Trader.id == TraderWork.trader_id)
    if trader_id:
        stmt = stmt.where(TraderWork.trader_id == trader_id)
    if status:
        stmt = stmt.where(TraderWork.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(TraderWork.work_date.desc())
                      .offset((p.page - 1) * p.page_size).limit(p.page_size)).all()
    return paged([{"id": str(w.id), "number": w.number, "work_date": w.work_date.isoformat(), "trader": t,
                   "product": w.product, "quantity": str(w.quantity),
                   "rate": str(w.rate) if w.rate is not None else None,
                   "amount": str(w.amount) if w.amount is not None else None, "status": w.status}
                  for w, t in rows], int(total or 0), p)


@router.post("/trader-work", status_code=201)
def add_trader_work(body: TraderWorkIn, db: Session = Depends(get_db),
                    user: User = Depends(perms.require("Purchases"))):
    if body.quantity <= 0:
        raise Invalid("Quantity must be positive.")
    rate = db.scalar(select(TraderRate.rate).where(TraderRate.trader_id == body.trader_id,
                                                   func.lower(TraderRate.product) == body.product.strip().lower()))
    w = TraderWork(number=next_number(db, "TRADER_WORK"), work_date=body.work_date or shop_today(),
                   trader_id=body.trader_id, product=body.product.strip(), quantity=body.quantity,
                   rate=rate, amount=money(rate * body.quantity) if rate is not None else None,
                   department_id=body.department_id, status="UNBILLED" if rate is not None else "RATE_PENDING",
                   created_by_user_id=user.id)
    db.add(w)
    log(db, user, "traderWork", w.number)
    db.commit()
    return {"id": str(w.id), "number": w.number, "status": w.status}
