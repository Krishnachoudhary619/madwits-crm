"""Masters, settings, users and customer profile."""


from datetime import UTC, date, datetime
from datetime import date as Date  # field named date shadows datetime.date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v2.common import Body, Page, paged
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models import Customer, User
from app.models.erp import (
    CustomerCreditLimit,
    CustomerSpecialRate,
    Department,
    Document,
    Product,
    ProductionJob,
    Setting,
    Trader,
    TraderRate,
    Vendor,
)
from app.services.erp import documents as docs
from app.services.erp import khata as khata_svc
from app.services.erp import perms
from app.services.erp.common import (
    Conflict, Invalid, NotFound, log, money, normalize_phone, require_customer_name,
    require_mobile, resolve_customer,
)

router = APIRouter()


def _save(db: Session, user: User, action: str, ref: str | None = None) -> None:
    log(db, user, action, ref)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("That name or key already exists.") from exc


# ---------- settings ----------

@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return {s.key: s.value for s in db.scalars(select(Setting))}


@router.put("/settings")
def put_settings(body: dict[str, str], db: Session = Depends(get_db),
                 user: User = Depends(perms.require_owner)):
    for key, value in body.items():
        row = db.get(Setting, key[:80])
        if row:
            row.value = str(value)
        else:
            db.add(Setting(key=key[:80], value=str(value)))
    _save(db, user, "saveSettings", ",".join(body)[:80])
    return {s.key: s.value for s in db.scalars(select(Setting))}


# ---------- generic masters ----------

class DepartmentIn(Body):
    name: str | None = None
    kind: str | None = None
    sequence: int | None = None
    is_active: bool | None = None


class VendorIn(Body):
    name: str | None = None
    phone: str | None = None
    is_active: bool | None = None


class ProductIn(Body):
    name: str | None = None
    default_rate: Decimal | None = None
    default_rate_type: str | None = None
    is_active: bool | None = None


class TraderIn(Body):
    name: str | None = None
    phone: str | None = None
    is_active: bool | None = None


MASTERS = {
    "departments": (Department, DepartmentIn, ("name", "kind", "sequence", "is_active"), Department.sequence),
    "vendors": (Vendor, VendorIn, ("name", "phone", "is_active"), Vendor.name),
    "products": (Product, ProductIn, ("name", "default_rate", "default_rate_type", "is_active"), Product.name),
    "traders": (Trader, TraderIn, ("name", "phone", "is_active"), Trader.name),
}


def _row(obj, fields) -> dict:
    out = {"id": str(obj.id)}
    for f in fields:
        v = getattr(obj, f)
        out[f] = str(v) if isinstance(v, Decimal) else v
    return out


def _register(name: str, model, schema, fields, order) -> None:
    def list_rows(active_only: bool = False, q: str | None = None, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
        stmt = select(model)
        if active_only:
            stmt = stmt.where(model.is_active.is_(True))
        if q:
            stmt = stmt.where(model.name.ilike(f"%{q.strip()}%"))
        return [_row(r, fields) for r in db.scalars(stmt.order_by(order).limit(500))]

    def create(body: schema, db: Session = Depends(get_db), user: User = Depends(get_current_user)):  # type: ignore[valid-type]
        if name == "products":
            perms.check(user, "New Bill", "Quotation")
        else:
            perms.check_owner(user)
        data = body.data()
        if not (data.get("name") or "").strip():
            raise Invalid("Name is required.")
        data["name"] = data["name"].strip()
        obj = model(**data)
        db.add(obj)
        _save(db, user, f"create_{name}", obj.name)
        return _row(obj, fields)

    def update(item_id: UUID, body: schema, db: Session = Depends(get_db),  # type: ignore[valid-type]
               user: User = Depends(perms.require_owner)):
        obj = db.get(model, item_id)
        if obj is None:
            raise NotFound("Record not found.")
        for k, v in body.data().items():
            if v is not None:
                setattr(obj, k, v.strip() if isinstance(v, str) else v)
        _save(db, user, f"update_{name}", obj.name)
        return _row(obj, fields)

    router.add_api_route(f"/{name}", list_rows, methods=["GET"], name=f"list_{name}")
    router.add_api_route(f"/{name}", create, methods=["POST"], status_code=201, name=f"create_{name}")
    router.add_api_route(f"/{name}/{{item_id}}", update, methods=["PATCH"], name=f"update_{name}")


for _name, _spec in MASTERS.items():
    _register(_name, *_spec)


class TraderRateIn(Body):
    trader_id: UUID
    product: str
    rate: Decimal


@router.get("/trader-rates")
def trader_rates(trader_id: UUID | None = None, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    stmt = select(TraderRate)
    if trader_id:
        stmt = stmt.where(TraderRate.trader_id == trader_id)
    return [{"id": str(r.id), "trader_id": str(r.trader_id), "product": r.product, "rate": str(r.rate)}
            for r in db.scalars(stmt.order_by(TraderRate.product).limit(500))]


@router.post("/trader-rates")
def upsert_trader_rate(body: TraderRateIn, db: Session = Depends(get_db),
                       user: User = Depends(perms.require_owner)):
    row = db.scalar(select(TraderRate).where(TraderRate.trader_id == body.trader_id,
                                             func.lower(TraderRate.product) == body.product.strip().lower()))
    if row is None:
        row = TraderRate(trader_id=body.trader_id, product=body.product.strip(), rate=body.rate)
        db.add(row)
    else:
        row.rate = body.rate
    _save(db, user, "saveTraderRate", body.product[:80])
    return {"id": str(row.id), "product": row.product, "rate": str(row.rate)}


# ---------- users ----------

class UserIn(Body):
    display_name: str | None = None
    username: str | None = None
    password: str | None = None
    role: str | None = None
    permissions: list[str] | None = None
    department_id: UUID | None = None
    is_active: bool | None = None


class PasswordIn(Body):
    password: str


class ChangePasswordIn(Body):
    current_password: str
    new_password: str


def _user_out(u: User) -> dict:
    return {"id": str(u.id), "display_name": u.display_name, "username": u.username, "role": u.role,
            "permissions": sorted(perms.effective_permissions(u)),
            "custom_permissions": u.permissions or [],
            "department_id": str(u.department_id) if u.department_id else None,
            "is_active": u.is_active,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}


def _check_password(pw: str | None) -> str:
    if not pw or len(pw) < 8:
        raise Invalid("Password must be at least 8 characters.")
    return pw


def _check_role_perms(data: dict) -> None:
    role = data.get("role")
    if role is not None and role not in ("OWNER", *perms.STAFF_ROLES):
        raise Invalid("Unknown role.")
    if data.get("permissions") is not None:
        bad = [p for p in data["permissions"] if p not in perms.PERMISSIONS]
        if bad:
            raise Invalid(f"Unknown permissions: {', '.join(bad)}.")


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {**_user_out(user), "is_owner": perms.is_owner(user)}


@router.post("/me/change-password")
def change_password(body: ChangePasswordIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if not verify_password(body.current_password, user.password_hash):
        raise Invalid("Current password is incorrect.")
    user.password_hash = hash_password(_check_password(body.new_password))
    user.session_version += 1
    _save(db, user, "changePassword", user.username)
    return {"ok": True}


@router.get("/users/attribution-options")
def attribution_options(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(select(User).where(User.is_active.is_(True), User.deleted_at.is_(None))
                      .order_by(User.display_name))
    return [{"id": str(u.id), "display_name": u.display_name, "role": u.role} for u in rows]


@router.get("/users")
def list_users(db: Session = Depends(get_db), _: User = Depends(perms.require_owner)):
    rows = db.scalars(select(User).where(User.deleted_at.is_(None)).order_by(User.display_name))
    return {"items": [_user_out(u) for u in rows], "permissions": list(perms.PERMISSIONS),
            "role_defaults": {k: list(v) for k, v in perms.ROLE_DEFAULTS.items()}}


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), user: User = Depends(perms.require_owner)):
    data = body.data()
    _check_role_perms(data)
    if not (data.get("display_name") or "").strip() or not (data.get("username") or "").strip():
        raise Invalid("Name and username are required.")
    role = data.get("role") or "OFFICE"
    new = User(display_name=data["display_name"].strip(), username=data["username"].strip().lower(),
               password_hash=hash_password(_check_password(data.get("password"))), role=role,
               permissions=data.get("permissions") or list(perms.ROLE_DEFAULTS.get(role, ())),
               department_id=data.get("department_id"), is_active=True)
    db.add(new)
    _save(db, user, "createUser", new.username)
    return _user_out(new)


def _target(db: Session, user_id: UUID) -> User:
    u = db.get(User, user_id)
    if u is None or u.deleted_at is not None:
        raise NotFound("User not found.")
    return u


@router.patch("/users/{user_id}")
def update_user(user_id: UUID, body: UserIn, db: Session = Depends(get_db),
                user: User = Depends(perms.require_owner)):
    target = _target(db, user_id)
    data = body.data()
    _check_role_perms(data)
    if target.id == user.id and (data.get("is_active") is False or
                                 (data.get("role") and data["role"] not in perms.OWNER_ROLES)):
        raise Conflict("You cannot deactivate or demote your own account.")
    for key in ("display_name", "role", "permissions", "department_id", "is_active"):
        if key in data:
            setattr(target, key, data[key])
    if "username" in data and data["username"]:
        target.username = data["username"].strip().lower()
    if data.get("is_active") is False or "role" in data or "permissions" in data:
        target.session_version += 1
    _save(db, user, "updateUser", target.username)
    return _user_out(target)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: UUID, body: PasswordIn, db: Session = Depends(get_db),
                   user: User = Depends(perms.require_owner)):
    target = _target(db, user_id)
    target.password_hash = hash_password(_check_password(body.password))
    target.session_version += 1
    _save(db, user, "resetPassword", target.username)
    return {"ok": True}


@router.post("/users/{user_id}/force-logout")
def force_logout(user_id: UUID, db: Session = Depends(get_db), user: User = Depends(perms.require_owner)):
    target = _target(db, user_id)
    target.session_version += 1
    _save(db, user, "forceLogout", target.username)
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(user_id: UUID, reassign_to_user_id: UUID | None = None, db: Session = Depends(get_db),
                user: User = Depends(perms.require_owner)):
    target = _target(db, user_id)
    if target.id == user.id:
        raise Conflict("You cannot delete your own account.")
    reassign = _target(db, reassign_to_user_id) if reassign_to_user_id else None
    for job in db.scalars(select(ProductionJob).where(ProductionJob.assigned_user_id == target.id)):
        job.assigned_user_id = reassign.id if reassign else None
    target.is_active = False
    target.deleted_at = datetime.now(UTC)
    target.session_version += 1
    _save(db, user, "deleteUser", target.username)
    return {"ok": True}


# ---------- customers ----------

class CreditLimitIn(Body):
    limit_amount: Decimal | None = None


class SpecialRateIn(Body):
    customer_id: UUID
    spec_key: str
    description: str
    rate: Decimal


@router.get("/customers")
def search_customers(q: str | None = None, p: Page = Depends(), db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "New Bill", "Quotation", "Sales Register", "Payments")
    stmt = select(Customer).where(Customer.is_active.is_(True))
    if q and q.strip():
        term = q.strip()
        digits = normalize_phone(term)
        conds = [Customer.name.ilike(f"%{term}%")]
        if len(digits) >= 3:
            conds.append(func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Customer.name).offset((p.page - 1) * p.page_size).limit(p.page_size))
    return paged([{"id": str(c.id), "name": c.name, "phone": c.phone, "address": c.address,
                   "business_name": c.business_name} for c in rows], int(total or 0), p)


class CustomerPatch(Body):
    name: str
    phone: str
    address: str | None = None
    business_name: str | None = None


@router.patch("/customers/{customer_id}")
def patch_customer(customer_id: UUID, body: CustomerPatch, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFound("Customer not found.")
    name = require_customer_name(body.name)
    phone = require_mobile(body.phone)
    customer.name = name
    customer.phone = phone
    customer.address = (body.address or "").strip() or None
    customer.business_name = (body.business_name or "").strip() or None
    log(db, user, "saveCustomer", customer.phone)
    db.commit()
    return {"id": str(customer.id), "name": customer.name, "phone": customer.phone,
            "address": customer.address, "business_name": customer.business_name}


@router.get("/customers/{customer_id}")
def customer_profile(customer_id: UUID, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    c = db.get(Customer, customer_id)
    if c is None:
        raise NotFound("Customer not found.")
    bills = db.scalars(select(Document).where(Document.customer_id == c.id)
                       .order_by(Document.doc_date.desc(), Document.number.desc()).limit(200)).all()
    rows = [docs.serialize(db, d) for d in bills]
    active = [r for r in rows if r["doc_type"] == "BILL" and r["status"] == "ACTIVE"]
    limit = db.get(CustomerCreditLimit, c.id)
    rates = db.scalars(select(CustomerSpecialRate).where(CustomerSpecialRate.customer_id == c.id))
    return {
        "id": str(c.id), "name": c.name, "phone": c.phone, "address": c.address,
        "business_name": c.business_name, "notes": c.notes,
        "lifetime_sales": str(sum((money(r["total"]) for r in active), money(0))),
        "received": str(sum((money(r["received"]) for r in active), money(0))),
        "outstanding": str(sum((money(r["balance"]) for r in active), money(0))),
        "bill_count": len(active),
        "credit_limit": str(limit.limit_amount) if limit else None,
        "special_rates": [{"id": str(s.id), "spec_key": s.spec_key, "description": s.description,
                           "rate": str(s.rate)} for s in rates],
        "documents": rows,
    }


class CustomerIn(Body):
    name: str | None = None
    phone: str
    address: str | None = None


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "New Bill")
    name = require_customer_name(body.name)
    phone = require_mobile(body.phone)
    customer = resolve_customer(db, customer_id=None, phone=phone, name=name, address=body.address)
    log(db, user, "saveCustomer", customer.phone)
    db.commit()
    return {"id": str(customer.id), "name": customer.name, "phone": customer.phone, "address": customer.address}


class KhataPartyIn(Body):
    name: str
    phone: str
    address: str | None = None
    business_name: str | None = None


class KhataEntryIn(Body):
    kind: str = ""
    date: Date | None = None
    name: str | None = None
    description: str | None = None
    qty: Decimal | None = None
    quantity: Decimal | None = None
    rate: Decimal | None = None
    amount: Decimal | None = None
    mode: str | None = None
    notes: str | None = None


@router.get("/khata/parties")
def list_khata_parties(q: str | None = None, date_from: date | None = None, date_to: date | None = None,
                       sort: str | None = None, p: Page = Depends(), db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    return khata_svc.search_parties(db, q, p.page, p.page_size, date_from, date_to, sort)


@router.post("/khata/parties", status_code=201)
def create_khata_party(body: KhataPartyIn, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    out = khata_svc.create_party(db, user, **body.model_dump())
    db.commit()
    return out


@router.patch("/khata/parties/{party_id}")
def patch_khata_party(party_id: UUID, body: KhataPartyIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    out = khata_svc.update_party(db, user, party_id, **body.model_dump())
    db.commit()
    return out


@router.get("/khata/parties/{party_id}")
def khata_statement(party_id: UUID, date_from: date | None = None, date_to: date | None = None,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    return khata_svc.statement(db, party_id, date_from, date_to)


@router.get("/khata/parties/{party_id}/share-text")
def khata_share_text(party_id: UUID, date_from: date | None = None, date_to: date | None = None,
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    perms.check(user, "Customer Search", "Sales Register", "Payments")
    data = khata_svc.statement(db, party_id, date_from, date_to)
    log(db, user, "shareWhatsApp", data["customer"]["phone"], kind="khata")
    db.commit()
    return {"text": khata_svc.share_text(db, data), "phone": data["customer"]["phone"]}


@router.post("/khata/parties/{party_id}/entries", status_code=201)
def add_khata_entry(party_id: UUID, body: KhataEntryIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    out = khata_svc.add_entry(db, user, party_id, body.model_dump())
    db.commit()
    return out


@router.patch("/khata/entries/{entry_id}")
def patch_khata_entry(entry_id: UUID, body: KhataEntryIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    out = khata_svc.update_entry(db, user, entry_id, body.model_dump())
    db.commit()
    return out


@router.put("/customers/{customer_id}/credit-limit")
def set_credit_limit(customer_id: UUID, body: CreditLimitIn, db: Session = Depends(get_db),
                     user: User = Depends(perms.require_owner)):
    row = db.get(CustomerCreditLimit, customer_id)
    if body.limit_amount is None:
        if row:
            db.delete(row)
    elif row:
        row.limit_amount = money(body.limit_amount)
    else:
        db.add(CustomerCreditLimit(customer_id=customer_id, limit_amount=money(body.limit_amount)))
    _save(db, user, "creditLimit", str(customer_id))
    return {"limit_amount": str(body.limit_amount) if body.limit_amount is not None else None}


@router.post("/pricing/special-rates")
def set_special_rate(body: SpecialRateIn, db: Session = Depends(get_db),
                     user: User = Depends(perms.require_owner)):
    row = db.scalar(select(CustomerSpecialRate).where(CustomerSpecialRate.customer_id == body.customer_id,
                                                      CustomerSpecialRate.spec_key == body.spec_key))
    if row is None:
        row = CustomerSpecialRate(customer_id=body.customer_id, spec_key=body.spec_key,
                                  description=body.description, rate=body.rate)
        db.add(row)
    else:
        row.rate, row.description = body.rate, body.description
    _save(db, user, "specialRate", body.description[:80])
    return {"id": str(row.id), "rate": str(row.rate)}


@router.get("/pricing/special-rates")
def special_rates(customer_id: UUID = Query(...), db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    perms.check(user, "New Bill", "Quotation", "Customer Search")
    rows = db.scalars(select(CustomerSpecialRate).where(CustomerSpecialRate.customer_id == customer_id))
    return [{"id": str(s.id), "spec_key": s.spec_key, "description": s.description, "rate": str(s.rate)}
            for s in rows]
