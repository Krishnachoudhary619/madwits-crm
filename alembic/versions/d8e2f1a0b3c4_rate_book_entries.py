"""isolated inhouse and outsource rate books

Revision ID: d8e2f1a0b3c4
Revises: c4a91d7e2b10
Create Date: 2026-12-22

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d8e2f1a0b3c4"
down_revision: Union[str, Sequence[str], None] = "c4a91d7e2b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rate_book_entries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("book", sa.String(length=16), nullable=False),
        sa.Column("product", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("supplier", sa.String(length=150), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("purchase_rate", sa.Numeric(12, 2), nullable=False),
        sa.Column("selling_rate", sa.Numeric(12, 2), nullable=False),
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("book IN ('INHOUSE', 'OUTSOURCE')", name="ck_rate_book_entries_book"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_rate_book_entries_book_date",
        "rate_book_entries",
        ["book", "rate_date", "created_at"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_rate_book_entries_book_date", table_name="rate_book_entries")
    op.drop_table("rate_book_entries")
