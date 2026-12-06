"""txn_s10a：自动优惠、优惠券、新客首单记录；订单行加 PROMOTION、COUPON（S10a）

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-06 21:02:45.649728
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_CHECKS = {
    ("order_line", "ck_order_line_kind"): (
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT', 'DEPOSIT', 'PROMOTION', 'COUPON')",
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT', 'DEPOSIT')",
    ),
    ("order_line", "ck_order_line_amount_sign"): (
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT', 'DEPOSIT') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT',"
        " 'PROMOTION') AND amount_fen <= 0) OR kind IN ('COUPON')",
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT', 'DEPOSIT') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT')"
        " AND amount_fen <= 0)",
    ),
}


def _apply(new: bool) -> None:
    for (table, name), (cond_new, cond_old) in _CHECKS.items():
        op.drop_constraint(op.f(name), table, schema="txn", type_="check")
        op.create_check_constraint(
            name.removeprefix(f"ck_{table}_"),
            table,
            cond_new if new else cond_old,
            schema="txn",
        )


def upgrade() -> None:
    _apply(True)
    op.create_table(
        "coupon_template",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("valid_days", sa.Integer(), nullable=False),
        sa.Column("stackable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('AMOUNT_OFF', 'PERCENT_OFF', 'HOURS')", name=op.f("ck_coupon_template_kind")
        ),
        sa.CheckConstraint(
            "valid_days BETWEEN 1 AND 365", name=op.f("ck_coupon_template_valid_days")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coupon_template")),
        schema="txn",
    )
    op.create_table(
        "first_time_order",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_first_time_order")),
        sa.UniqueConstraint("store_id", "user_id", name="uq_first_time_order_user"),
        schema="txn",
    )
    op.create_table(
        "promotion",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("stackable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('TIME_DISCOUNT', 'PACKAGE', 'NEW_CUSTOMER')", name=op.f("ck_promotion_kind")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_promotion")),
        schema="txn",
    )
    op.create_table(
        "coupon",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("stackable", sa.Boolean(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "(status = 'LOCKED') = (order_id IS NOT NULL AND used_at IS NULL) OR status = 'USED'",
            name=op.f("ck_coupon_locked_order"),
        ),
        sa.CheckConstraint(
            "status IN ('AVAILABLE', 'LOCKED', 'USED', 'REVOKED')", name=op.f("ck_coupon_status")
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["txn.coupon_template.id"],
            name=op.f("fk_coupon_template_id_coupon_template"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coupon")),
        schema="txn",
    )
    op.create_index("ix_coupon_order", "coupon", ["order_id"], unique=False, schema="txn")
    op.create_index("ix_coupon_user", "coupon", ["user_id", "status"], unique=False, schema="txn")


def downgrade() -> None:
    _apply(False)
    op.drop_index("ix_coupon_user", table_name="coupon", schema="txn")
    op.drop_index("ix_coupon_order", table_name="coupon", schema="txn")
    op.drop_table("coupon", schema="txn")
    op.drop_table("promotion", schema="txn")
    op.drop_table("first_time_order", schema="txn")
    op.drop_table("coupon_template", schema="txn")
