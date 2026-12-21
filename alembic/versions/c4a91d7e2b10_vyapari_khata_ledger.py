"""vyapari khata ledger isolated from bills

Revision ID: c4a91d7e2b10
Revises: 599e5e53b2c2
Create Date: 2026-12-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c4a91d7e2b10"
down_revision: Union[str, Sequence[str], None] = "599e5e53b2c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "khata_parties",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=False),
        sa.Column("business_name", sa.String(length=200), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_khata_parties_name", "khata_parties", ["name"])
    op.create_index("ix_khata_parties_phone", "khata_parties", ["phone"])
    op.create_table(
        "khata_entries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=True),
        sa.Column("rate", sa.Numeric(12, 4), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kind IN ('JOB', 'PAYMENT')", name="ck_khata_entries_kind"),
        sa.ForeignKeyConstraint(["party_id"], ["khata_parties.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_khata_entries_party_date", "khata_entries", ["party_id", "entry_date"])


def downgrade() -> None:
    op.drop_index("ix_khata_entries_party_date", table_name="khata_entries")
    op.drop_table("khata_entries")
    op.drop_index("ix_khata_parties_phone", table_name="khata_parties")
    op.drop_index("ix_khata_parties_name", table_name="khata_parties")
    op.drop_table("khata_parties")
