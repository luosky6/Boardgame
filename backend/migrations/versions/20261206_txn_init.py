"""txn_init：价格版本、节假日、订单、订单行、支付、支付分摊（S5a）

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06 03:42:19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS txn")
    op.create_table(
        "holiday",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("day_type", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=32), nullable=True),
        sa.CheckConstraint("day_type IN ('WORKDAY', 'HOLIDAY')", name=op.f("ck_holiday_day_type")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_holiday")),
        sa.UniqueConstraint("store_id", "day", name="uq_holiday_day"),
        schema="txn",
    )
    op.create_table(
        "pricing_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="DRAFT", nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "status = 'DRAFT' OR effective_from IS NOT NULL",
            name=op.f("ck_pricing_version_published_has_from"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PUBLISHED', 'RETIRED')", name=op.f("ck_pricing_version_status")
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_pricing_version_effective_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pricing_version")),
        sa.UniqueConstraint("store_id", "version_no", name="uq_pricing_version_no"),
        schema="txn",
    )
    op.create_table(
        "sales_order",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("pay_code", sa.String(length=32), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("bill_to_user_id", sa.Uuid(), nullable=True),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("subtotal_fen", sa.Integer(), nullable=False),
        sa.Column("adjust_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_fen", sa.Integer(), nullable=False),
        sa.Column("paid_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "pricing_version_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column("quote_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("overpaid", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF')",
            name=op.f("ck_sales_order_source_type"),
        ),
        sa.CheckConstraint(
            "status IN ('QUOTED', 'OUTSTANDING', 'PAID', 'VOIDED', 'WRITTEN_OFF')",
            name=op.f("ck_sales_order_status"),
        ),
        sa.CheckConstraint("adjust_fen <= 0", name=op.f("ck_sales_order_adjust_non_positive")),
        sa.CheckConstraint("paid_fen >= 0", name=op.f("ck_sales_order_paid_non_negative")),
        sa.CheckConstraint(
            "total_fen = subtotal_fen + adjust_fen AND total_fen >= 0",
            name=op.f("ck_sales_order_total"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sales_order")),
        sa.UniqueConstraint("pay_code", name="uq_sales_order_pay_code"),
        sa.UniqueConstraint("store_id", "code", name="uq_sales_order_code"),
        schema="txn",
    )
    op.create_index(
        "ix_sales_order_business_day",
        "sales_order",
        ["store_id", "business_day"],
        unique=False,
        schema="txn",
    )
    op.create_index(
        "ix_sales_order_source",
        "sales_order",
        ["source_type", "source_id"],
        unique=False,
        schema="txn",
    )
    op.create_index(
        "ix_sales_order_user_status",
        "sales_order",
        ["bill_to_user_id", "status"],
        unique=False,
        schema="txn",
    )
    op.create_table(
        "order_line",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("ref_type", sa.String(length=16), nullable=True),
        sa.Column("ref_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(length=128), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("amount_fen", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(kind = 'SEAT_TIME' AND amount_fen >= 0) OR (kind = 'ADJUSTMENT' AND amount_fen <= 0)",
            name=op.f("ck_order_line_amount_sign"),
        ),
        sa.CheckConstraint("kind IN ('SEAT_TIME', 'ADJUSTMENT')", name=op.f("ck_order_line_kind")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["txn.sales_order.id"], name=op.f("fk_order_line_order_id_sales_order")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_line")),
        schema="txn",
    )
    op.create_index("ix_order_line_order", "order_line", ["order_id"], unique=False, schema="txn")
    op.create_index(
        "ix_order_line_ref", "order_line", ["ref_type", "ref_id"], unique=False, schema="txn"
    )
    op.create_table(
        "payment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("amount_fen", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("provider_txn_id", sa.String(length=64), nullable=True),
        sa.Column("prepay", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("payer_user_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "channel IN ('WECHAT', 'CASH', 'OTHER_OFFLINE')", name=op.f("ck_payment_channel")
        ),
        sa.CheckConstraint(
            "status IN ('INITIATED', 'CONFIRMED', 'FAILED', 'CLOSED')",
            name=op.f("ck_payment_status"),
        ),
        sa.CheckConstraint("amount_fen > 0", name=op.f("ck_payment_amount_positive")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["txn.sales_order.id"], name=op.f("fk_payment_order_id_sales_order")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment")),
        schema="txn",
    )
    op.create_index("ix_payment_order", "payment", ["order_id"], unique=False, schema="txn")
    op.create_index(
        "uq_payment_order_initiated",
        "payment",
        ["order_id"],
        unique=True,
        schema="txn",
        postgresql_where=sa.text("status = 'INITIATED'"),
    )
    op.create_index(
        "uq_payment_provider_txn",
        "payment",
        ["channel", "provider_txn_id"],
        unique=True,
        schema="txn",
        postgresql_where=sa.text("provider_txn_id IS NOT NULL"),
    )
    op.create_table(
        "payment_allocation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("amount_fen", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_fen > 0", name=op.f("ck_payment_allocation_amount_positive")),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["txn.sales_order.id"],
            name=op.f("fk_payment_allocation_order_id_sales_order"),
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["txn.payment.id"],
            name=op.f("fk_payment_allocation_payment_id_payment"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_allocation")),
        sa.UniqueConstraint("payment_id", "order_id", name="uq_payment_allocation"),
        schema="txn",
    )


def downgrade() -> None:
    op.drop_table("payment_allocation", schema="txn")
    op.drop_index(
        "uq_payment_provider_txn",
        table_name="payment",
        schema="txn",
        postgresql_where=sa.text("provider_txn_id IS NOT NULL"),
    )
    op.drop_index(
        "uq_payment_order_initiated",
        table_name="payment",
        schema="txn",
        postgresql_where=sa.text("status = 'INITIATED'"),
    )
    op.drop_index("ix_payment_order", table_name="payment", schema="txn")
    op.drop_table("payment", schema="txn")
    op.drop_index("ix_order_line_ref", table_name="order_line", schema="txn")
    op.drop_index("ix_order_line_order", table_name="order_line", schema="txn")
    op.drop_table("order_line", schema="txn")
    op.drop_index("ix_sales_order_user_status", table_name="sales_order", schema="txn")
    op.drop_index("ix_sales_order_source", table_name="sales_order", schema="txn")
    op.drop_index("ix_sales_order_business_day", table_name="sales_order", schema="txn")
    op.drop_table("sales_order", schema="txn")
    op.drop_table("pricing_version", schema="txn")
    op.drop_table("holiday", schema="txn")
    op.execute("DROP SCHEMA IF EXISTS txn")
