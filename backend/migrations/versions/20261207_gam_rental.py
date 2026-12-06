"""gam_rental：租借表，库存状态加 RENTED（S12b spec §6）

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-07 03:03:22.948951
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COPY_OLD = (
    "status IN ('ON_SHELF', 'ON_TABLE', 'TO_RESHELVE', 'INSPECTION', 'MAINTENANCE', 'RETIRED')"
)
_COPY_NEW = "status IN ('ON_SHELF', 'ON_TABLE', 'TO_RESHELVE', 'INSPECTION', 'MAINTENANCE', 'RETIRED', 'RENTED')"


def _copy_status(cond: str) -> None:
    op.drop_constraint("ck_game_copy_status", "game_copy", schema="gam")
    op.create_check_constraint("status", "game_copy", cond, schema="gam")


def upgrade() -> None:
    _copy_status(_COPY_NEW)
    op.create_table(
        "rental",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("copy_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=64), nullable=True),
        sa.Column("deposit_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("deposit_order_id", sa.Uuid(), nullable=True),
        sa.Column("rented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("condition", sa.String(length=8), nullable=True),
        sa.Column("condition_note", sa.String(length=200), nullable=True),
        sa.Column("rent_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("overdue_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("damage_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("fee_order_id", sa.Uuid(), nullable=True),
        sa.Column("cancel_reason", sa.String(length=200), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("returned_by", sa.Uuid(), nullable=True),
        sa.Column("status_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "condition IS NULL OR condition IN ('OK', 'MISSING', 'DAMAGED')",
            name=op.f("ck_rental_condition"),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'ACTIVE', 'OVERDUE', 'RETURNED', 'CANCELLED', 'LOST')",
            name=op.f("ck_rental_status"),
        ),
        sa.CheckConstraint("days >= 1", name=op.f("ck_rental_days_positive")),
        sa.CheckConstraint(
            "deposit_fen >= 0 AND rent_fen >= 0 AND overdue_fen >= 0 AND damage_fen >= 0",
            name=op.f("ck_rental_amounts_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["copy_id"], ["gam.game_copy.asset_id"], name=op.f("fk_rental_copy_id_game_copy")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rental")),
        schema="gam",
    )
    op.create_index(
        "ix_rental_store_status",
        "rental",
        ["store_id", "status", "due_at"],
        unique=False,
        schema="gam",
    )
    op.create_index("ix_rental_user", "rental", ["user_id", "status"], unique=False, schema="gam")
    op.create_index(
        "uq_rental_open_copy",
        "rental",
        ["copy_id"],
        unique=True,
        schema="gam",
        postgresql_where=sa.text("status IN ('PENDING', 'ACTIVE', 'OVERDUE')"),
    )


def downgrade() -> None:
    _copy_status(_COPY_OLD)
    op.drop_index(
        "uq_rental_open_copy",
        table_name="rental",
        schema="gam",
        postgresql_where=sa.text("status IN ('PENDING', 'ACTIVE', 'OVERDUE')"),
    )
    op.drop_index("ix_rental_user", table_name="rental", schema="gam")
    op.drop_index("ix_rental_store_status", table_name="rental", schema="gam")
    op.drop_table("rental", schema="gam")
