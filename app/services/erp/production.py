"""Production job workflow: fixed status machine over configurable departments."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Customer, User
from app.models.erp import Department, Document, ProductionJob, ProductionJobEvent, Vendor
from app.services.erp import perms
from app.services.erp.common import Conflict, Forbidden, Invalid, NotFound, active_user, log, money

FLOWS = {
    "DESIGN": {
        "DESIGN_PENDING": ("DESIGNING",),
        "DESIGNING": ("APPROVAL_PENDING",),
        "APPROVAL_PENDING": ("APPROVED", "DESIGNING"),
        "APPROVED": ("QUEUED",),
    },
    "IN_HOUSE": {"QUEUED": ("PRINTING",), "PRINTING": ("FINISHING",), "FINISHING": ("READY",)},
    "OUTSOURCE": {
        "QUEUED": ("FILE_SENT",), "FILE_SENT": ("IN_PRODUCTION",),
        "IN_PRODUCTION": ("DISPATCHED",), "DISPATCHED": ("RECEIVED",), "RECEIVED": ("READY",),
    },
    "DIRECT_DELIVERY": {"QUEUED": ("READY",)},
}
CLOSED = ("DELIVERED", "CANCELLED")


def allowed_next(job: ProductionJob) -> list[str]:
    if job.status == "READY":
        return ["DELIVERED"]
    return list(FLOWS.get(job.department.kind, {}).get(job.status, ()))


def _load(db: Session, job_id: UUID) -> ProductionJob:
    job = db.scalar(select(ProductionJob).where(ProductionJob.id == job_id)
                    .options(selectinload(ProductionJob.department), selectinload(ProductionJob.item),
                             selectinload(ProductionJob.document))
                    .with_for_update(of=ProductionJob))
    if job is None:
        raise NotFound("Job not found.")
    return job


def _guard(user: User, job: ProductionJob, *, to_status: str | None = None, informed: bool = False) -> None:
    if perms.has(user, "Assign Jobs"):
        return
    perms.check(user, "Update Jobs")
    role = user.role
    if role == "DESIGNER" and job.department.kind != "DESIGN":
        raise Forbidden("Designers can only update jobs in the design department.")
    if role == "PRODUCTION":
        if job.department_id != user.department_id:
            raise Forbidden("You can only update jobs in your department.")
        if to_status == "DELIVERED":
            raise Forbidden("Production users cannot mark jobs delivered.")
    if role == "OFFICE" and not informed and not (job.status == "READY" and to_status == "DELIVERED"):
        raise Forbidden("Office users can only mark ready jobs delivered or informed.")


def _event(db: Session, job: ProductionJob, user: User, attributed: User, event: str, *,
           from_status=None, to_status=None, from_dept=None, to_dept=None, notes=None, **detail) -> None:
    db.add(ProductionJobEvent(
        job_id=job.id, event=event, from_status=from_status, to_status=to_status,
        from_department_id=from_dept, to_department_id=to_dept, operator_user_id=user.id,
        attributed_user_id=attributed.id, notes=notes,
        detail={k: str(v) for k, v in detail.items() if v is not None}))


def _check_expected(job: ProductionJob, expected: str | None) -> None:
    if expected and expected != job.status:
        raise Conflict(f"Job {job.job_number} was updated by someone else (now {job.status}). Refresh.")


def _active_job(job: ProductionJob) -> None:
    if job.status in CLOSED:
        raise Conflict(f"Job {job.job_number} is {job.status.lower()}.")


def change_status(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    job = _load(db, job_id)
    to_status = data.get("to_status")
    if not to_status:
        raise Invalid("Select the next status.")
    _guard(user, job, to_status=to_status)
    _check_expected(job, data.get("expected_status"))
    _active_job(job)
    if to_status not in allowed_next(job):
        raise Conflict(f"Cannot move {job.job_number} from {job.status} to {to_status}.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    from_status, from_dept = job.status, job.department_id
    if from_status == "APPROVED" and to_status == "QUEUED":
        _move(db, job, data.get("department_id") or job.target_department_id)
    if from_status == "APPROVAL_PENDING" and to_status == "DESIGNING":
        job.artwork_version += 1
    job.status = to_status
    _event(db, job, user, attributed, "status", from_status=from_status, to_status=to_status,
           from_dept=from_dept, to_dept=job.department_id, notes=data.get("notes"))
    log(db, user, "updateJob", job.job_number, status=to_status, attributed=attributed.username)
    return job


def _move(db: Session, job: ProductionJob, department_id) -> None:
    dept = db.get(Department, department_id) if department_id else None
    if dept is None or not dept.is_active:
        raise Invalid("Select an active destination department.")
    if dept.kind == "DESIGN":
        raise Invalid("Choose a production department, not design.")
    job.department_id = dept.id
    job.department = dept
    job.target_department_id = dept.id


def route(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    perms.check(user, "Assign Jobs")
    job = _load(db, job_id)
    _check_expected(job, data.get("expected_status"))
    _active_job(job)
    if job.status not in ("QUEUED", "APPROVED", "DESIGN_PENDING"):
        raise Conflict("Only queued, approved or design-pending jobs can be routed.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    from_status, from_dept = job.status, job.department_id
    _move(db, job, data.get("department_id"))
    job.status = "QUEUED"
    _event(db, job, user, attributed, "route", from_status=from_status, to_status="QUEUED",
           from_dept=from_dept, to_dept=job.department_id, notes=data.get("notes"))
    log(db, user, "routeJob", job.job_number)
    return job


def design_ready(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    job = _load(db, job_id)
    _guard(user, job, to_status="QUEUED")
    _check_expected(job, data.get("expected_status"))
    _active_job(job)
    if job.department.kind != "DESIGN":
        raise Conflict("Design Ready applies to jobs in the design department.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    if data.get("final_design_charge") not in (None, ""):
        _set_design_charge(db, job, money(data["final_design_charge"]))
    job.file_location = (data.get("file_location") or "").strip() or job.file_location
    from_status, from_dept = job.status, job.department_id
    _move(db, job, data.get("department_id") or job.target_department_id)
    job.status = "QUEUED"
    _event(db, job, user, attributed, "design_ready", from_status=from_status, to_status="QUEUED",
           from_dept=from_dept, to_dept=job.department_id, notes=data.get("notes"),
           charge=job.final_design_charge, file=job.file_location)
    log(db, user, "designReady", job.job_number)
    return job


def _set_design_charge(db: Session, job: ProductionJob, charge) -> None:
    from app.services.erp.documents import _recompute_total, received

    if charge < 0:
        raise Invalid("Design charge cannot be negative.")
    doc = db.scalar(select(Document).where(Document.id == job.document_id)
                    .options(selectinload(Document.items)).with_for_update(of=Document))
    item = next(i for i in doc.items if i.id == job.document_item_id)
    item.design_charge = charge
    job.final_design_charge = charge
    if doc.status == "ACTIVE" and received(db, doc.id) > _recompute_total(doc):
        raise Conflict("The new design charge makes the bill total less than the amount received.")


def direct_ready(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    job = _load(db, job_id)
    _guard(user, job, to_status="READY")
    _check_expected(job, data.get("expected_status"))
    _active_job(job)
    if not data.get("confirm"):
        raise Invalid("Confirm to mark this job ready directly.")
    if job.status == "READY":
        raise Conflict("Job is already ready.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    from_status = job.status
    job.status = "READY"
    _event(db, job, user, attributed, "direct_ready", from_status=from_status, to_status="READY",
           notes=data.get("notes"))
    log(db, user, "directReady", job.job_number)
    return job


def assign(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    perms.check(user, "Assign Jobs")
    job = _load(db, job_id)
    _active_job(job)
    assignee = active_user(db, data.get("user_id"), user) if data.get("user_id") else None
    attributed = active_user(db, data.get("attributed_user_id"), user)
    job.assigned_user_id = assignee.id if assignee else None
    _event(db, job, user, attributed, "assign", assignee=assignee.username if assignee else "-")
    log(db, user, "assignJob", job.job_number, to=assignee.username if assignee else None)
    return job


def mark_informed(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    job = _load(db, job_id)
    _guard(user, job, informed=True)
    if job.status != "READY":
        raise Conflict("Only ready jobs can be marked informed.")
    attributed = active_user(db, data.get("attributed_user_id"), user)
    job.customer_informed_at = datetime.now(UTC)
    _event(db, job, user, attributed, "informed", notes=data.get("notes"))
    log(db, user, "markInformed", job.job_number)
    return job


def update_details(db: Session, user: User, job_id: UUID, data: dict) -> ProductionJob:
    job = _load(db, job_id)
    _guard(user, job)
    _active_job(job)
    attributed = active_user(db, data.get("attributed_user_id"), user)
    if "vendor_id" in data:
        if data["vendor_id"] and db.get(Vendor, data["vendor_id"]) is None:
            raise NotFound("Vendor not found.")
        job.vendor_id = data["vendor_id"] or None
    for key in ("vendor_due_date", "file_location", "notes", "due_date"):
        if key in data:
            setattr(job, key, data[key] or None)
    if "vendor_cost" in data:
        job.vendor_cost = money(data["vendor_cost"]) if data["vendor_cost"] not in (None, "") else None
    if data.get("final_design_charge") not in (None, ""):
        _set_design_charge(db, job, money(data["final_design_charge"]))
    _event(db, job, user, attributed, "details", notes=data.get("notes"))
    return job


def visible_query(user: User):
    stmt = select(ProductionJob).join(Department, Department.id == ProductionJob.department_id)
    if perms.has(user, "Assign Jobs"):
        return stmt
    if user.role == "DESIGNER":
        return stmt.where(Department.kind == "DESIGN")
    if user.role == "PRODUCTION":
        return stmt.where(ProductionJob.department_id == user.department_id)
    return stmt


def list_jobs(db: Session, user: User, *, department_id=None, status=None, q=None,
              assigned_to_me=False, include_closed=False, call_pending=False,
              page=1, page_size=50) -> tuple[list[ProductionJob], int]:
    perms.check(user, "Pending Work", "Update Jobs", "Assign Jobs")
    stmt = visible_query(user).join(Customer, Customer.id == ProductionJob.customer_id)
    if department_id:
        stmt = stmt.where(ProductionJob.department_id == department_id)
    if status:
        stmt = stmt.where(ProductionJob.status == status)
    elif not include_closed:
        stmt = stmt.where(ProductionJob.status.notin_(CLOSED))
    if call_pending:
        stmt = stmt.where(ProductionJob.status == "READY", ProductionJob.customer_informed_at.is_(None))
    if assigned_to_me:
        stmt = stmt.where(ProductionJob.assigned_user_id == user.id)
    if q and q.strip():
        term = q.strip()
        digits = re.sub(r"\D", "", term)
        conds = [ProductionJob.job_number.ilike(f"%{term}%"), Customer.name.ilike(f"%{term}%")]
        if len(digits) >= 3:
            conds.append(func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.options(selectinload(ProductionJob.department),
                                   selectinload(ProductionJob.item),
                                   selectinload(ProductionJob.document).selectinload(Document.customer))
                      .order_by(ProductionJob.due_date.asc().nulls_last(), ProductionJob.created_at)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return list(rows), int(total or 0)


def serialize(job: ProductionJob, names: dict | None = None) -> dict:
    names = names or {}
    doc, item = job.document, job.item
    return {
        "id": str(job.id), "job_number": job.job_number, "status": job.status,
        "document_id": str(job.document_id), "bill_number": doc.number,
        "customer_name": doc.customer.name, "customer_phone": doc.customer.phone,
        "description": item.description, "size_text": item.size_text,
        "quantity": str(item.quantity), "material": item.material, "finish": item.finish,
        "department_id": str(job.department_id), "department": job.department.name,
        "department_kind": job.department.kind,
        "target_department_id": str(job.target_department_id) if job.target_department_id else None,
        "assigned_user_id": str(job.assigned_user_id) if job.assigned_user_id else None,
        "assigned_name": names.get(job.assigned_user_id),
        "vendor_id": str(job.vendor_id) if job.vendor_id else None,
        "vendor_due_date": job.vendor_due_date.isoformat() if job.vendor_due_date else None,
        "vendor_cost": str(job.vendor_cost) if job.vendor_cost is not None else None,
        "file_location": job.file_location, "artwork_version": job.artwork_version,
        "design_charge": str(item.design_charge),
        "final_design_charge": str(job.final_design_charge) if job.final_design_charge is not None else None,
        "customer_informed_at": job.customer_informed_at.isoformat() if job.customer_informed_at else None,
        "due_date": job.due_date.isoformat() if job.due_date else None,
        "notes": job.notes, "allowed_next": allowed_next(job),
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def events(db: Session, job_id: UUID) -> list[dict]:
    rows = db.scalars(select(ProductionJobEvent).where(ProductionJobEvent.job_id == job_id)
                      .order_by(ProductionJobEvent.created_at)).all()
    users = {u.id: u.display_name for u in db.scalars(select(User))}
    return [{"event": e.event, "from_status": e.from_status, "to_status": e.to_status,
             "operator": users.get(e.operator_user_id), "attributed": users.get(e.attributed_user_id),
             "notes": e.notes, "detail": e.detail, "at": e.created_at.isoformat()} for e in rows]
