"""v2 ERP tables: document layer, production, receipts, masters and ledgers.

See docs/03-database-design.md section 17. v1 tables stay untouched so the
existing system keeps working during the parallel run.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


def _fk(target: str, *, nullable: bool = False) -> Mapped:
    return mapped_column(
        Uuid(as_uuid=True), ForeignKey(target, ondelete="RESTRICT"), nullable=nullable
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _updated() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


def _money(*, nullable: bool = False, default: str | None = "0") -> Mapped:
    kw = {"server_default": text(default)} if default is not None else {}
    return mapped_column(Numeric(12, 2), nullable=nullable, **kw)


def _active() -> Mapped[bool]:
    return mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


DOC_TYPES = ("BILL", "QUOTATION")
DOC_STATUSES = ("ACTIVE", "CANCELLED")
UNITS = ("mm", "cm", "inch", "ft")
RATE_TYPES = ("PIECE", "SQ_FT", "SQ_IN", "JOB")
DEPARTMENT_KINDS = ("DESIGN", "IN_HOUSE", "OUTSOURCE", "DIRECT_DELIVERY")
JOB_STATUSES = (
    "DESIGN_PENDING", "DESIGNING", "APPROVAL_PENDING", "APPROVED", "QUEUED",
    "PRINTING", "FINISHING", "FILE_SENT", "IN_PRODUCTION", "DISPATCHED",
    "RECEIVED", "READY", "DELIVERED", "CANCELLED",
)
ENQUIRY_STATUSES = (
    "NEW_ENQUIRY", "FOLLOW_UP_PENDING", "CUSTOMER_REVISITED", "ORDER_CONFIRMED",
    "ORDER_LOST", "ON_HOLD", "NO_RESPONSE",
)
ADJUSTMENT_KINDS = ("REFUND", "DUPLICATE_ENTRY")
TRADER_WORK_STATUSES = ("UNBILLED", "RATE_PENDING", "BILLED")
KHATA_ENTRY_KINDS = ("JOB", "PAYMENT")
RATE_BOOKS = ("INHOUSE", "OUTSOURCE")


def _in(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    joined = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({joined})", name=name)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    updated_at: Mapped[datetime] = _updated()


class NumberSequence(Base):
    __tablename__ = "number_sequences"
    scope: Mapped[str] = mapped_column(String(24), primary_key=True)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    next_value: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="1")
    pad: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (
        _in("kind", DEPARTMENT_KINDS, "ck_departments_kind"),
        Index("uq_departments_active_name", "name", unique=True,
              postgresql_where=text("is_active = true")),
    )
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = _active()
    created_at: Mapped[datetime] = _created()


class Vendor(Base):
    __tablename__ = "vendors"
    __table_args__ = (
        Index("uq_vendors_active_name", "name", unique=True,
              postgresql_where=text("is_active = true")),
    )
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[bool] = _active()
    created_at: Mapped[datetime] = _created()


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        _in("default_rate_type", RATE_TYPES, "ck_products_rate_type"),
        Index("uq_products_lower_name", text("lower(name)"), unique=True),
    )
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    default_rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, server_default="0")
    default_rate_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default="PIECE")
    is_active: Mapped[bool] = _active()
    created_at: Mapped[datetime] = _created()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        _in("doc_type", DOC_TYPES, "ck_documents_type"),
        _in("status", DOC_STATUSES, "ck_documents_status"),
        CheckConstraint("total >= 0", name="ck_documents_total"),
        Index("ix_documents_customer_id", "customer_id"),
        Index("ix_documents_doc_date", "doc_date"),
        Index("ix_documents_status_type", "status", "doc_type"),
    )
    id: Mapped[uuid.UUID] = _pk()
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    doc_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ACTIVE")
    customer_id: Mapped[uuid.UUID] = _fk("customers.id")
    customer_address: Mapped[str | None] = mapped_column(Text)
    doc_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date | None] = mapped_column(Date)
    total: Mapped[Decimal] = _money()
    source_document_id: Mapped[uuid.UUID | None] = _fk("documents.id", nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    attributed_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    customer = relationship("Customer")
    items: Mapped[list[DocumentItem]] = relationship(
        back_populates="document", order_by="DocumentItem.position"
    )


class DocumentItem(Base):
    __tablename__ = "document_items"
    __table_args__ = (
        UniqueConstraint("document_id", "position", name="uq_document_items_position"),
        _in("unit", UNITS, "ck_document_items_unit"),
        _in("rate_type", RATE_TYPES, "ck_document_items_rate_type"),
        CheckConstraint("quantity > 0", name="ck_document_items_qty"),
        CheckConstraint("rate >= 0 AND discount >= 0 AND design_charge >= 0 AND amount >= 0",
                        name="ck_document_items_money"),
    )
    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    product_id: Mapped[uuid.UUID | None] = _fk("products.id", nullable=True)
    size_text: Mapped[str | None] = mapped_column(String(120))
    width: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    height: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    unit: Mapped[str] = mapped_column(String(8), nullable=False, server_default="inch")
    rate_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default="PIECE")
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    discount: Mapped[Decimal] = _money()
    design_charge: Mapped[Decimal] = _money()
    material: Mapped[str | None] = mapped_column(String(200))
    finish: Mapped[str | None] = mapped_column(String(200))
    needs_design: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    target_department_id: Mapped[uuid.UUID | None] = _fk("departments.id", nullable=True)
    amount: Mapped[Decimal] = _money()
    is_removed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    document: Mapped[Document] = relationship(back_populates="items")


class DocumentRevision(Base):
    __tablename__ = "document_revisions"
    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    before_state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    after_state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    old_total: Mapped[Decimal] = _money(default=None)
    new_total: Mapped[Decimal] = _money(default=None)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class DocumentCancellation(Base):
    __tablename__ = "document_cancellations"
    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False, unique=True,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reversed_amount: Mapped[Decimal] = _money()
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class ProductionJob(Base):
    __tablename__ = "production_jobs"
    __table_args__ = (
        _in("status", JOB_STATUSES, "ck_production_jobs_status"),
        Index("ix_production_jobs_status", "status"),
        Index("ix_production_jobs_department", "department_id"),
        Index("ix_production_jobs_assigned", "assigned_user_id"),
        Index("ix_production_jobs_document", "document_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    job_number: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    document_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_items.id", ondelete="RESTRICT"),
        nullable=False, unique=True,
    )
    customer_id: Mapped[uuid.UUID] = _fk("customers.id")
    department_id: Mapped[uuid.UUID] = _fk("departments.id")
    target_department_id: Mapped[uuid.UUID | None] = _fk("departments.id", nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    assigned_user_id: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = _fk("vendors.id", nullable=True)
    vendor_due_date: Mapped[date | None] = mapped_column(Date)
    vendor_cost: Mapped[Decimal | None] = _money(nullable=True, default=None)
    file_location: Mapped[str | None] = mapped_column(Text)
    artwork_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    final_design_charge: Mapped[Decimal | None] = _money(nullable=True, default=None)
    customer_informed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    document: Mapped[Document] = relationship()
    item: Mapped[DocumentItem] = relationship()
    department: Mapped[Department] = relationship(foreign_keys=[department_id])
    vendor = relationship("Vendor")
    customer = relationship("Customer")
    assigned_user = relationship("User", foreign_keys=[assigned_user_id])


class ProductionJobEvent(Base):
    __tablename__ = "production_job_events"
    __table_args__ = (Index("ix_production_job_events_job", "job_id", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = _fk("production_jobs.id")
    event: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str | None] = mapped_column(String(24))
    from_department_id: Mapped[uuid.UUID | None] = _fk("departments.id", nullable=True)
    to_department_id: Mapped[uuid.UUID | None] = _fk("departments.id", nullable=True)
    operator_user_id: Mapped[uuid.UUID] = _fk("users.id")
    attributed_user_id: Mapped[uuid.UUID] = _fk("users.id")
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Receipt(Base):
    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_receipts_amount"),
        Index("ix_receipts_document_paid", "document_id", "paid_on"),
    )
    id: Mapped[uuid.UUID] = _pk()
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    amount: Mapped[Decimal] = _money(default=None)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(160))
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class PaymentAdjustment(Base):
    __tablename__ = "payment_adjustments"
    __table_args__ = (
        _in("kind", ADJUSTMENT_KINDS, "ck_payment_adjustments_kind"),
        CheckConstraint("amount > 0", name="ck_payment_adjustments_amount"),
    )
    id: Mapped[uuid.UUID] = _pk()
    receipt_id: Mapped[uuid.UUID | None] = _fk("receipts.id", nullable=True)
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    cancellation_id: Mapped[uuid.UUID | None] = _fk("document_cancellations.id", nullable=True)
    amount: Mapped[Decimal] = _money(default=None)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    adjusted_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class Enquiry(Base):
    __tablename__ = "enquiries"
    __table_args__ = (
        _in("status", ENQUIRY_STATUSES, "ck_enquiries_status"),
        Index("ix_enquiries_status_follow", "status", "follow_up_date"),
    )
    id: Mapped[uuid.UUID] = _pk()
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    customer_id: Mapped[uuid.UUID | None] = _fk("customers.id", nullable=True)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    product: Mapped[str] = mapped_column(String(200), nullable=False)
    specification: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, server_default="1")
    committed_rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="NEW_ENQUIRY")
    follow_up_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    converted_document_id: Mapped[uuid.UUID | None] = _fk("documents.id", nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    attributed_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class QuoteFollowup(Base):
    __tablename__ = "quote_followups"
    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = _fk("documents.id")
    next_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), nullable=False, server_default="OPEN")
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class CustomerSpecialRate(Base):
    __tablename__ = "customer_special_rates"
    __table_args__ = (UniqueConstraint("customer_id", "spec_key", name="uq_special_rate_spec"),)
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID] = _fk("customers.id")
    spec_key: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    updated_at: Mapped[datetime] = _updated()


class CustomerCreditLimit(Base):
    __tablename__ = "customer_credit_limits"
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), primary_key=True
    )
    limit_amount: Mapped[Decimal] = _money(default=None)
    updated_at: Mapped[datetime] = _updated()


class DiscountApproval(Base):
    __tablename__ = "discount_approvals"
    id: Mapped[uuid.UUID] = _pk()
    requested_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="PENDING")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    decided_by_user_id: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_document_id: Mapped[uuid.UUID | None] = _fk("documents.id", nullable=True)
    created_at: Mapped[datetime] = _created()


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[uuid.UUID] = _pk()
    spent_on: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    amount: Mapped[Decimal] = _money(default=None)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[uuid.UUID] = _pk()
    purchased_on: Mapped[date] = mapped_column(Date, nullable=False)
    vendor_id: Mapped[uuid.UUID] = _fk("vendors.id")
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    amount: Mapped[Decimal] = _money(default=None)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()


class PurchaseRate(Base):
    __tablename__ = "purchase_rates"
    id: Mapped[uuid.UUID] = _pk()
    vendor_id: Mapped[uuid.UUID] = _fk("vendors.id")
    material: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    rated_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = _created()


class Trader(Base):
    __tablename__ = "traders"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    is_active: Mapped[bool] = _active()
    created_at: Mapped[datetime] = _created()


class TraderRate(Base):
    __tablename__ = "trader_rates"
    __table_args__ = (UniqueConstraint("trader_id", "product", name="uq_trader_rates_product"),)
    id: Mapped[uuid.UUID] = _pk()
    trader_id: Mapped[uuid.UUID] = _fk("traders.id")
    product: Mapped[str] = mapped_column(String(200), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    updated_at: Mapped[datetime] = _updated()


class TraderWork(Base):
    __tablename__ = "trader_work"
    __table_args__ = (_in("status", TRADER_WORK_STATUSES, "ck_trader_work_status"),)
    id: Mapped[uuid.UUID] = _pk()
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    trader_id: Mapped[uuid.UUID] = _fk("traders.id")
    product: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    amount: Mapped[Decimal | None] = _money(nullable=True, default=None)
    department_id: Mapped[uuid.UUID | None] = _fk("departments.id", nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()

    trader = relationship("Trader")


class KhataParty(Base):
    """Vyapari account. Isolated from CRM customers and bills."""
    __tablename__ = "khata_parties"
    __table_args__ = (
        Index("ix_khata_parties_name", "name"),
        Index("ix_khata_parties_phone", "phone"),
    )
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    business_name: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = _active()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class KhataEntry(Base):
    """Job (udhari) or payment (jama) on a vyapari khata. Never a bill or receipt."""
    __tablename__ = "khata_entries"
    __table_args__ = (
        _in("kind", KHATA_ENTRY_KINDS, "ck_khata_entries_kind"),
        Index("ix_khata_entries_party_date", "party_id", "entry_date"),
    )
    id: Mapped[uuid.UUID] = _pk()
    party_id: Mapped[uuid.UUID] = _fk("khata_parties.id")
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    amount: Mapped[Decimal] = _money(default=None)
    mode: Mapped[str | None] = mapped_column(String(24))
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class RateBookEntry(Base):
    """Isolated in-house / outsource price diary. Not a purchase, bill or stock row."""

    __tablename__ = "rate_book_entries"
    __table_args__ = (
        _in("book", RATE_BOOKS, "ck_rate_book_entries_book"),
        Index(
            "ix_rate_book_entries_book_date",
            "book",
            "rate_date",
            "created_at",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = _pk()
    book: Mapped[str] = mapped_column(String(16), nullable=False)
    product: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    supplier: Mapped[str] = mapped_column(String(150), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    purchase_rate: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    selling_rate: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = _fk("users.id")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActivityLog(Base):
    __tablename__ = "activity_log"
    __table_args__ = (Index("ix_activity_log_created_at", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    created_at: Mapped[datetime] = _created()
    user_id: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True)
    username: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'"))
