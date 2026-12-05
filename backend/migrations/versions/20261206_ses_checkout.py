"""ses_checkout：结账单、结账单玩家；玩家新增结账相关状态（S5a）

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06 03:42:19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "checkout",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="OPEN", nullable=False),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "status IN ('OPEN', 'CANCELLED', 'COMPLETED')", name=op.f("ck_checkout_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkout")),
        schema="ses",
    )
    op.create_index("ix_checkout_order", "checkout", ["order_id"], unique=False, schema="ses")
    op.create_index(
        "ix_checkout_status", "checkout", ["store_id", "status"], unique=False, schema="ses"
    )
    op.create_table(
        "checkout_seat",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("checkout_id", sa.Uuid(), nullable=False),
        sa.Column("seat_id", sa.Uuid(), nullable=False),
        sa.Column("end_override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", sa.String(length=200), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.ForeignKeyConstraint(
            ["checkout_id"], ["ses.checkout.id"], name=op.f("fk_checkout_seat_checkout_id_checkout")
        ),
        sa.ForeignKeyConstraint(
            ["seat_id"], ["ses.seat.id"], name=op.f("fk_checkout_seat_seat_id_seat")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkout_seat")),
        schema="ses",
    )
    op.create_index(
        "ix_checkout_seat_checkout", "checkout_seat", ["checkout_id"], unique=False, schema="ses"
    )
    op.create_index(
        "uq_checkout_seat_active",
        "checkout_seat",
        ["seat_id"],
        unique=True,
        schema="ses",
        postgresql_where=sa.text("active"),
    )

    # 玩家新状态与结账类型（state-machines §2）
    op.drop_constraint(op.f("ck_seat_status"), "seat", schema="ses", type_="check")
    op.create_check_constraint(
        op.f("ck_seat_status"),
        "seat",
        "status IN ('ACTIVE', 'QUOTED', 'CLOSED', 'CLOSED_WITH_DEBT', 'WRITTEN_OFF', 'REMOVED')",
        schema="ses",
    )
    op.create_check_constraint(
        op.f("ck_seat_close_type"),
        "seat",
        "close_type IN ('REMOVED', 'PAID', 'DEBT', 'WRITTEN_OFF')",
        schema="ses",
    )
    # 一人一个计费中玩家（R5）：结账中（QUOTED）也算计费中
    op.drop_index("uq_seat_user_billing", table_name="seat", schema="ses")
    op.create_index(
        "uq_seat_user_billing",
        "seat",
        ["user_id"],
        unique=True,
        schema="ses",
        postgresql_where=sa.text("status IN ('ACTIVE', 'QUOTED') AND user_id IS NOT NULL"),
    )
    op.drop_constraint(op.f("ck_seat_event_type"), "seat_event", schema="ses", type_="check")
    op.create_check_constraint(
        op.f("ck_seat_event_type"),
        "seat_event",
        "type IN ('ADDED', 'BOUND', 'UNBOUND', 'NOTE_CHANGED', 'REMOVED', 'MOVED_IN', 'MOVED_OUT',"
        " 'START_CORRECTED', 'QUOTED', 'QUOTE_CANCELLED', 'CLOSED')",
        schema="ses",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_seat_event_type"), "seat_event", schema="ses", type_="check")
    op.create_check_constraint(
        op.f("ck_seat_event_type"),
        "seat_event",
        "type IN ('ADDED', 'BOUND', 'UNBOUND', 'NOTE_CHANGED', 'REMOVED', 'MOVED_IN', 'MOVED_OUT',"
        " 'START_CORRECTED')",
        schema="ses",
    )
    op.drop_index("uq_seat_user_billing", table_name="seat", schema="ses")
    op.create_index(
        "uq_seat_user_billing",
        "seat",
        ["user_id"],
        unique=True,
        schema="ses",
        postgresql_where=sa.text("status IN ('ACTIVE') AND user_id IS NOT NULL"),
    )
    op.drop_constraint(op.f("ck_seat_close_type"), "seat", schema="ses", type_="check")
    op.drop_constraint(op.f("ck_seat_status"), "seat", schema="ses", type_="check")
    op.create_check_constraint(
        op.f("ck_seat_status"), "seat", "status IN ('ACTIVE', 'REMOVED')", schema="ses"
    )
    op.drop_index(
        "uq_checkout_seat_active",
        table_name="checkout_seat",
        schema="ses",
        postgresql_where=sa.text("active"),
    )
    op.drop_index("ix_checkout_seat_checkout", table_name="checkout_seat", schema="ses")
    op.drop_table("checkout_seat", schema="ses")
    op.drop_index("ix_checkout_status", table_name="checkout", schema="ses")
    op.drop_index("ix_checkout_order", table_name="checkout", schema="ses")
    op.drop_table("checkout", schema="ses")
