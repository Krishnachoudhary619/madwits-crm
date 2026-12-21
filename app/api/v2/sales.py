
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v2.common import Body, Page, paged
from app.db.session import get_db
from app.models import Customer, User
from app.models.erp import Document, DocumentRevision, PaymentAdjustment, ProductionJob, Receipt
from app.services.erp import documents as docs
from app.services.erp import payments as pay
from app.services.erp import perms
from app.services.erp import production as prod
from app.services.erp.common import NotFound, money

router = APIRouter()


class LineIn(Body):
    id: UUID | None = None
    description: str
    product_id: UUID | None = None
    size_text: str | None = None
    width: Decimal | None = None
    height: Decimal | None = None
    unit: str = "inch"
    rate_type: str = "PIECE"
    quantity: Decimal = Decimal(1)
    rate: Decimal = Decimal(0)
    discount: Decimal = Decimal(0)
    design_charge: Decimal = Decimal(0)
    material: str | None = None
    finish: str | None = None
    needs_design: bool = True
    target_department_id: UUID | None = None


class DocumentIn(Body):
    doc_type: str = "BILL"
    customer_id: UUID | None = None
    customer_name: str | None = None
    phone: str | None = None
    address: str | None = None
    doc_date: date | None = None
    delivery_date: date | None = None
    items: list[LineIn]
    advance: Decimal | None = None
    advance_mode: str | None = None
    attributed_user_id: UUID | None = None


class RevisionIn(Body):
    reason: str
    items: list[LineIn]
    delivery_date: date | None = None
    attributed_user_id: UUID | None = None


class CancelIn(Body):
    reason: str
    adjustment_type: str


class ConvertIn(Body):
    delivery_date: date | None = None
    advance: Decimal | None = None
    advance_mode: str | None = None
    attributed_user_id: UUID | None = None


class DiscountRequestIn(Body):
    phone: str
    items: list[LineIn]


class DecisionIn(Body):
    approve: bool


def _payload(body: DocumentIn | RevisionIn) -> dict:
    data = body.data()
    data["items"] = [line.model_dump() for line in body.items]
    return data


def _full(db: Session, doc: Document, warnings: list[str] | None = None) -> dict:
    out = docs.serialize(db, doc, with_items=True)
    out["warnings"] = warnings or []
    return out


@router.get("/documents")
def list_documents(doc_type: str | None = None, status: str | None = None, q: str | None = None,
                   date_from: date | None = None, date_to: date | None = None,
                   customer_id: UUID | None = None, p: Page = Depends(),
                   db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if doc_type == "QUOTATION":
        perms.check(user, "Quotation", "Sales Register")
    elif customer_id:
        perms.check(user, "Customer Search", "Sales Register")
    else:
        perms.check(user, "Sales Register")
    rows, total = docs.list_documents(db, doc_type=doc_type, status=status, q=q, date_from=date_from,
                                      date_to=date_to, customer_id=customer_id, page=p.page,
                                      page_size=p.page_size)
    return paged([docs.serialize(db, d) for d in rows], total, p)


@router.post("/documents", status_code=201)
def create_document(body: DocumentIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    doc, warnings = docs.create_document(db, user, _payload(body))
    db.commit()
    return _full(db, docs.get_document(db, doc.id), warnings)


@router.get("/documents/{doc_id}")
def get_document(doc_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Sales Register", "Quotation", "Customer Search", "Payments")
    doc = docs.get_document(db, doc_id)
    out = _full(db, doc)
    out["receipts"] = pay.receipts_for(db, doc.id)
    out["revisions"] = [
        {"reason": r.reason, "old_total": str(r.old_total), "new_total": str(r.new_total),
         "at": r.created_at.isoformat()}
        for r in db.scalars(select(DocumentRevision).where(DocumentRevision.document_id == doc.id)
                            .order_by(DocumentRevision.created_at))
    ]
    out["jobs"] = [{"id": str(j.id), "job_number": j.job_number, "status": j.status,
                    "document_item_id": str(j.document_item_id)}
                   for j in db.scalars(select(ProductionJob).where(ProductionJob.document_id == doc.id)
                                       .order_by(ProductionJob.job_number))]
    out["share_text"] = docs.share_text(db, doc)
    return out


@router.post("/documents/{doc_id}/revisions")
def revise(doc_id: UUID, body: RevisionIn, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    doc = docs.revise_document(db, user, doc_id, _payload(body))
    db.commit()
    return _full(db, docs.get_document(db, doc.id))


@router.post("/documents/{doc_id}/cancel")
def cancel(doc_id: UUID, body: CancelIn, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    doc = docs.cancel_document(db, user, doc_id, body.reason, body.adjustment_type)
    db.commit()
    return _full(db, doc)


@router.post("/documents/{doc_id}/convert", status_code=201)
def convert(doc_id: UUID, body: ConvertIn, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    doc, warnings = docs.convert_quotation(db, user, doc_id, body.data())
    db.commit()
    return _full(db, docs.get_document(db, doc.id), warnings)


@router.get("/documents/{doc_id}/share-text")
def share_text(doc_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Sales Register", "Quotation", "Customer Search")
    doc = docs.get_document(db, doc_id)
    docs.log(db, user, "shareWhatsApp", doc.number)
    db.commit()
    return {"text": docs.share_text(db, doc), "phone": doc.customer.phone}


@router.get("/documents/{doc_id}/ledger")
def ledger(doc_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Payments", "Sales Register")
    doc = docs.get_document(db, doc_id)
    adjustments = db.scalars(select(PaymentAdjustment).where(PaymentAdjustment.document_id == doc.id)
                             .order_by(PaymentAdjustment.adjusted_on))
    return {**docs.serialize(db, doc), "receipts": pay.receipts_for(db, doc.id),
            "adjustments": [{"id": str(a.id), "amount": str(a.amount), "kind": a.kind,
                             "reason": a.reason, "adjusted_on": a.adjusted_on.isoformat()}
                            for a in adjustments]}


@router.post("/discount-approvals", status_code=201)
def request_discount(body: DiscountRequestIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    perms.check(user, "New Bill", "Edit Bill", "Quotation")
    a = docs.request_discount(db, user, body.phone, [line.model_dump(mode="json") for line in body.items])
    db.commit()
    return {"id": str(a.id), "status": a.status}


@router.get("/discount-approvals")
def list_discounts(db: Session = Depends(get_db), user: User = Depends(perms.require_owner)):
    from app.models.erp import DiscountApproval

    rows = db.scalars(select(DiscountApproval).where(DiscountApproval.status == "PENDING")
                      .order_by(DiscountApproval.created_at.desc()).limit(200))
    names = {u.id: u.display_name for u in db.scalars(select(User))}
    return [{"id": str(a.id), "requested_by": names.get(a.requested_by_user_id), "payload": a.payload,
             "at": a.created_at.isoformat()} for a in rows]


@router.post("/discount-approvals/{approval_id}/decide")
def decide_discount(approval_id: UUID, body: DecisionIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    a = docs.decide_discount(db, user, approval_id, body.approve)
    db.commit()
    return {"id": str(a.id), "status": a.status}


# ---------- payments ----------

class ReceiptIn(Body):
    document_id: UUID
    amount: Decimal
    mode: str
    reference: str | None = None
    paid_on: date | None = None
    notes: str | None = None


class AdjustmentIn(Body):
    receipt_id: UUID
    amount: Decimal
    reason: str


@router.get("/payments")
def list_payments(date_from: date | None = None, date_to: date | None = None, mode: str | None = None,
                  p: Page = Depends(), db: Session = Depends(get_db),
                  user: User = Depends(perms.require("Payments"))):
    conds = []
    if date_from:
        conds.append(Receipt.paid_on >= date_from)
    if date_to:
        conds.append(Receipt.paid_on <= date_to)
    if mode:
        conds.append(Receipt.mode == mode)
    stmt = (select(Receipt, Document.number, Customer.name, Document.customer_id)
            .join(Document, Document.id == Receipt.document_id)
            .join(Customer, Customer.id == Document.customer_id))
    summed = select(func.coalesce(func.sum(Receipt.amount), 0))
    if conds:
        stmt = stmt.where(*conds)
        summed = summed.where(*conds)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    amount_total = db.scalar(summed)
    rows = db.execute(stmt.order_by(Receipt.paid_on.desc(), Receipt.number.desc())
                      .offset((p.page - 1) * p.page_size).limit(p.page_size)).all()
    out = paged([{**pay.serialize(r), "bill_number": n, "customer_name": c, "customer_id": str(cid)}
                 for r, n, c, cid in rows],
                int(total or 0), p)
    out["amount_total"] = str(money(amount_total))
    return out


def _receipt_row(db: Session, receipt_id: UUID) -> tuple[Receipt, Document]:
    receipt = db.get(Receipt, receipt_id)
    if receipt is None:
        raise NotFound("Receipt not found.")
    doc = docs.get_document(db, receipt.document_id)
    return receipt, doc


@router.get("/payments/{receipt_id}")
def get_receipt(receipt_id: UUID, db: Session = Depends(get_db),
                user: User = Depends(perms.require("Payments"))):
    receipt, doc = _receipt_row(db, receipt_id)
    doc_out = docs.serialize(db, doc, with_items=True)
    return {
        **pay.serialize(receipt),
        "bill_number": doc.number,
        "customer_name": doc.customer.name,
        "customer_phone": doc.customer.phone,
        "customer_address": doc.customer_address or doc.customer.address,
        "bill_total": str(money(doc.total)),
        "balance": str(docs.balance(db, doc)),
        "items": doc_out["items"],
    }


@router.get("/payments/{receipt_id}/share-text")
def receipt_share_text(receipt_id: UUID, db: Session = Depends(get_db),
                       user: User = Depends(perms.require("Payments"))):
    receipt, doc = _receipt_row(db, receipt_id)
    docs.log(db, user, "shareWhatsApp", receipt.number, bill=doc.number, kind="receipt")
    db.commit()
    return {"text": pay.share_receipt_text(db, receipt, doc), "phone": doc.customer.phone}


@router.post("/payments", status_code=201)
def add_payment(body: ReceiptIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = docs.get_document(db, body.document_id, for_update=True)
    r = pay.add_receipt(db, user, doc, body.amount, body.mode, reference=body.reference,
                        paid_on=body.paid_on, notes=body.notes)
    db.commit()
    return {**pay.serialize(r), "balance": str(docs.balance(db, doc))}


@router.post("/payment-adjustments", status_code=201)
def refund(body: AdjustmentIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    adj = pay.refund_receipt(db, user, body.receipt_id, body.amount, body.reason)
    db.commit()
    return {"id": str(adj.id), "amount": str(money(adj.amount)), "kind": adj.kind}


# ---------- jobs ----------

class JobAction(Body):
    to_status: str | None = None
    expected_status: str | None = None
    department_id: UUID | None = None
    attributed_user_id: UUID | None = None
    notes: str | None = None
    file_location: str | None = None
    final_design_charge: Decimal | None = None
    vendor_id: UUID | None = None
    vendor_due_date: date | None = None
    vendor_cost: Decimal | None = None
    due_date: date | None = None
    confirm: bool = False
    user_id: UUID | None = None


def _job_out(db: Session, job: ProductionJob) -> dict:
    db.refresh(job)
    names = {u.id: u.display_name for u in db.scalars(select(User))}
    return prod.serialize(job, names)


@router.get("/jobs")
def list_jobs(department_id: UUID | None = None, status: str | None = None, q: str | None = None,
              mine: bool = False, include_closed: bool = False, call_pending: bool = False,
              p: Page = Depends(), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows, total = prod.list_jobs(db, user, department_id=department_id, status=status, q=q,
                                 assigned_to_me=mine, include_closed=include_closed,
                                 call_pending=call_pending, page=p.page, page_size=p.page_size)
    names = {u.id: u.display_name for u in db.scalars(select(User))}
    return paged([prod.serialize(j, names) for j in rows], total, p)


@router.get("/jobs/{job_id}/history")
def job_history(job_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Pending Work", "Update Jobs", "Assign Jobs", "Sales Register")
    if db.get(ProductionJob, job_id) is None:
        raise NotFound("Job not found.")
    return prod.events(db, job_id)


def _job_action(fn):
    def handler(job_id: UUID, body: JobAction, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
        job = fn(db, user, job_id, body.data())
        db.commit()
        return _job_out(db, job)
    return handler


for _path, _fn in (("status", prod.change_status), ("route", prod.route),
                   ("design-ready", prod.design_ready), ("direct-ready", prod.direct_ready),
                   ("assign", prod.assign), ("informed", prod.mark_informed),
                   ("details", prod.update_details)):
    router.add_api_route(f"/jobs/{{job_id}}/{_path}", _job_action(_fn), methods=["POST"],
                         name=f"job_{_path}")
