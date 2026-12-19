"""Dashboard and reports. All money derived from documents, receipts and adjustments."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.dates import shop_today
from app.models import Customer, User
from app.models.erp import (
    ActivityLog,
    Department,
    Document,
    DocumentCancellation,
    PaymentAdjustment,
    ProductionJob,
    Receipt,
)
from app.services.erp.common import money

def _local(col):
    return func.date(func.timezone("Asia/Kolkata", col))


BILL = and_(Document.doc_type == "BILL", Document.status == "ACTIVE")


def _paid_sub():
    return (select(Receipt.document_id, func.sum(Receipt.amount).label("paid"))
            .group_by(Receipt.document_id).subquery())


def _back_sub():
    return (select(PaymentAdjustment.document_id, func.sum(PaymentAdjustment.amount).label("back"))
            .group_by(PaymentAdjustment.document_id).subquery())


def _balance_rows(db: Session):
    paid, back = _paid_sub(), _back_sub()
    bal = (Document.total - func.coalesce(paid.c.paid, 0) + func.coalesce(back.c.back, 0)).label("bal")
    return (select(Document.id, Document.number, Document.doc_date, Document.customer_id, bal)
            .outerjoin(paid, paid.c.document_id == Document.id)
            .outerjoin(back, back.c.document_id == Document.id).where(BILL))


def _sales(db: Session, start: date, end: date) -> Decimal:
    return money(db.scalar(select(func.coalesce(func.sum(Document.total), 0))
                           .where(BILL, Document.doc_date >= start, Document.doc_date <= end)))


def _collected(db: Session, start: date, end: date) -> tuple[Decimal, Decimal]:
    gross = db.scalar(select(func.coalesce(func.sum(Receipt.amount), 0))
                      .where(Receipt.paid_on >= start, Receipt.paid_on <= end))
    back = db.scalar(select(func.coalesce(func.sum(PaymentAdjustment.amount), 0))
                     .where(PaymentAdjustment.adjusted_on >= start, PaymentAdjustment.adjusted_on <= end))
    return money(gross), money(back)


def _job_brief(rows) -> list[dict]:
    return [{"id": str(j.id), "job_number": j.job_number, "status": j.status,
             "bill_number": number, "customer_name": name, "customer_phone": phone,
             "department": dept, "description": desc,
             "due_date": j.due_date.isoformat() if j.due_date else None}
            for j, number, name, phone, dept, desc in rows]


def _job_rows(db: Session, *conds, limit: int = 20):
    from app.models.erp import DocumentItem

    return db.execute(
        select(ProductionJob, Document.number, Customer.name, Customer.phone, Department.name,
               DocumentItem.description)
        .join(Document, Document.id == ProductionJob.document_id)
        .join(Customer, Customer.id == ProductionJob.customer_id)
        .join(Department, Department.id == ProductionJob.department_id)
        .join(DocumentItem, DocumentItem.id == ProductionJob.document_item_id)
        .where(*conds).order_by(ProductionJob.due_date.asc().nulls_last()).limit(limit)).all()


def dashboard(db: Session) -> dict:
    today = shop_today()
    month_start = today.replace(day=1)
    gross, back = _collected(db, today, today)
    outstanding = db.scalar(select(func.coalesce(func.sum(_balance_rows(db).subquery().c.bal), 0)))
    open_jobs = ProductionJob.status.notin_(("DELIVERED", "CANCELLED"))
    donut = db.execute(select(Department.name, func.count(ProductionJob.id))
                       .join(ProductionJob, ProductionJob.department_id == Department.id)
                       .where(open_jobs, ProductionJob.status != "READY").group_by(Department.name, Department.sequence)
                       .order_by(Department.sequence)).all()
    week = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        week.append({"date": day.isoformat(), "sales": str(_sales(db, day, day))})
    months = []
    for m in range(1, 13):
        start = date(today.year, m, 1)
        end = date(today.year + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        months.append({"month": start.strftime("%Y-%m"), "sales": str(_sales(db, start, end))})
    ready = db.scalar(select(func.count()).select_from(ProductionJob).where(ProductionJob.status == "READY"))
    return {
        "tiles": {
            "today_sales": str(_sales(db, today, today)),
            "today_collection": str(gross - back),
            "monthly_sales": str(_sales(db, month_start, today)),
            "outstanding": str(money(outstanding)),
            "total_customers": db.scalar(select(func.count()).select_from(Customer)
                                         .where(Customer.is_active.is_(True))),
            "today_bills": db.scalar(select(func.count()).select_from(Document)
                                     .where(BILL, Document.doc_date == today)),
        },
        "departments": [{"department": n, "count": c} for n, c in donut],
        "ready": ready,
        "week": week,
        "months": months,
        "call_pending": _job_brief(_job_rows(db, ProductionJob.status == "READY",
                                             ProductionJob.customer_informed_at.is_(None))),
        "in_progress": _job_brief(_job_rows(db, open_jobs, ProductionJob.status != "READY")),
    }


def monthly(db: Session, start: date, end: date) -> dict:
    gross, back = _collected(db, start, end)
    bills = db.scalar(select(func.count()).select_from(Document)
                      .where(BILL, Document.doc_date >= start, Document.doc_date <= end))
    cancelled = db.scalar(select(func.count()).select_from(Document).where(
        Document.doc_type == "BILL", Document.status == "CANCELLED",
        Document.doc_date >= start, Document.doc_date <= end))
    days = db.execute(select(Document.doc_date, func.count(), func.sum(Document.total))
                      .where(BILL, Document.doc_date >= start, Document.doc_date <= end)
                      .group_by(Document.doc_date).order_by(Document.doc_date)).all()
    return {"from": start.isoformat(), "to": end.isoformat(), "sales": str(_sales(db, start, end)),
            "bills": bills, "cancelled_bills": cancelled, "collection_gross": str(gross),
            "refunds": str(back), "collection_net": str(gross - back),
            "daily": [{"date": d.isoformat(), "bills": n, "sales": str(money(s))} for d, n, s in days]}


def collections_by_mode(db: Session, start: date, end: date) -> dict:
    rows = db.execute(select(Receipt.mode, func.count(), func.sum(Receipt.amount))
                      .where(Receipt.paid_on >= start, Receipt.paid_on <= end)
                      .group_by(Receipt.mode).order_by(Receipt.mode)).all()
    gross, back = _collected(db, start, end)
    return {"modes": [{"mode": m, "count": n, "amount": str(money(a))} for m, n, a in rows],
            "gross": str(gross), "refunds": str(back), "net": str(gross - back)}


def outstanding_ageing(db: Session, page: int, page_size: int) -> dict:
    today = shop_today()
    sub = _balance_rows(db).subquery()
    rows = db.execute(select(sub, Customer.name, Customer.phone)
                      .join(Customer, Customer.id == sub.c.customer_id)
                      .where(sub.c.bal > 0).order_by(sub.c.doc_date)).all()
    buckets = {"0-30": Decimal(0), "31-60": Decimal(0), "61-90": Decimal(0), "90+": Decimal(0)}
    items = []
    for r in rows:
        age = (today - r.doc_date).days
        key = "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"
        buckets[key] += money(r.bal)
        items.append({"document_id": str(r.id), "number": r.number, "doc_date": r.doc_date.isoformat(),
                      "customer_id": str(r.customer_id), "customer_name": r.name,
                      "customer_phone": r.phone, "balance": str(money(r.bal)),
                      "age_days": age})
    start = (page - 1) * page_size
    return {"buckets": {k: str(money(v)) for k, v in buckets.items()},
            "total": str(money(sum(buckets.values()))), "count": len(items),
            "items": items[start:start + page_size]}


def top_customers(db: Session, start: date, end: date, limit: int = 50) -> list[dict]:
    rows = db.execute(select(Customer.id, Customer.name, Customer.phone, func.count(Document.id),
                             func.sum(Document.total))
                      .join(Document, Document.customer_id == Customer.id)
                      .where(BILL, Document.doc_date >= start, Document.doc_date <= end)
                      .group_by(Customer.id).order_by(func.sum(Document.total).desc()).limit(limit)).all()
    return [{"customer_id": str(i), "name": n, "phone": p, "bills": c, "sales": str(money(s))}
            for i, n, p, c, s in rows]


def inactive_customers(db: Session, days: int, limit: int = 200) -> list[dict]:
    cutoff = shop_today() - timedelta(days=days)
    last = func.max(Document.doc_date)
    rows = db.execute(select(Customer.id, Customer.name, Customer.phone, last, func.sum(Document.total))
                      .join(Document, Document.customer_id == Customer.id).where(BILL)
                      .group_by(Customer.id).having(last < cutoff).order_by(last.desc()).limit(limit)).all()
    return [{"customer_id": str(i), "name": n, "phone": p, "last_bill": d.isoformat(),
             "lifetime_sales": str(money(s))} for i, n, p, d, s in rows]


def cancellations(db: Session, start: date, end: date) -> list[dict]:
    users = {u.id: u.display_name for u in db.scalars(select(User))}
    rows = db.execute(select(DocumentCancellation, Document.number, Document.total, Customer.name)
                      .join(Document, Document.id == DocumentCancellation.document_id)
                      .join(Customer, Customer.id == Document.customer_id)
                      .where(_local(DocumentCancellation.created_at) >= start,
                             _local(DocumentCancellation.created_at) <= end)
                      .order_by(DocumentCancellation.created_at.desc())).all()
    return [{"number": num, "customer_name": name, "total": str(money(total)), "reason": c.reason,
             "adjustment_type": c.adjustment_type, "reversed_amount": str(money(c.reversed_amount)),
             "by": users.get(c.created_by_user_id), "at": c.created_at.isoformat()}
            for c, num, total, name in rows]


def staff_activity(db: Session, start: date, end: date, page: int, page_size: int) -> dict:
    cond = and_(_local(ActivityLog.created_at) >= start, _local(ActivityLog.created_at) <= end)
    summary = db.execute(select(ActivityLog.username, ActivityLog.action, func.count())
                         .where(cond).group_by(ActivityLog.username, ActivityLog.action)
                         .order_by(ActivityLog.username, ActivityLog.action)).all()
    total = db.scalar(select(func.count()).select_from(ActivityLog).where(cond))
    rows = db.scalars(select(ActivityLog).where(cond).order_by(ActivityLog.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"summary": [{"username": u, "action": a, "count": c} for u, a, c in summary],
            "total": total,
            "items": [{"at": r.created_at.isoformat(), "username": r.username, "role": r.role,
                       "action": r.action, "reference": r.reference, "detail": r.detail} for r in rows]}
