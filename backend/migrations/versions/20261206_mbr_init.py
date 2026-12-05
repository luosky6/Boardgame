"""mbr_init：会员产品、权益版本、会员卡、核销、储值账户与账本、学生资格（S5b）

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-06 05:37:04.342311
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS mbr")
    op.create_table(
        "membership_product",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("price_fen", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="ON_SALE", nullable=False),
        sa.Column("sort", sa.Integer(), server_default="0", nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("current_version_no", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "status IN ('ON_SALE', 'OFF_SALE')", name=op.f("ck_membership_product_status")
        ),
        sa.CheckConstraint("price_fen >= 0", name=op.f("ck_membership_product_price_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_product")),
        sa.UniqueConstraint("store_id", "code", name="uq_membership_product_code"),
        schema="mbr",
    )
    op.create_table(
        "student_verification",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("revoke_reason", sa.String(length=200), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_student_verification")),
        schema="mbr",
    )
    op.create_index(
        "ix_student_user",
        "student_verification",
        ["user_id", "created_at"],
        unique=False,
        schema="mbr",
    )
    op.create_table(
        "wallet_account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("principal_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("bonus_fen", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint("bonus_fen >= 0", name=op.f("ck_wallet_account_bonus_non_negative")),
        sa.CheckConstraint(
            "principal_fen >= 0", name=op.f("ck_wallet_account_principal_non_negative")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wallet_account")),
        sa.UniqueConstraint("store_id", "user_id", name="uq_wallet_account_user"),
        schema="mbr",
    )
    op.create_table(
        "benefit_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["mbr.membership_product.id"],
            name=op.f("fk_benefit_version_product_id_membership_product"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benefit_version")),
        sa.UniqueConstraint("product_id", "version_no", name="uq_benefit_version_no"),
        schema="mbr",
    )
    op.create_table(
        "wallet_ledger",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("bucket", sa.String(length=16), nullable=False),
        sa.Column("amount_fen", sa.Integer(), nullable=False),
        sa.Column("balance_after_fen", sa.Integer(), nullable=False),
        sa.Column("ref_type", sa.String(length=16), nullable=True),
        sa.Column("ref_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=80), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "bucket IN ('PRINCIPAL', 'BONUS')", name=op.f("ck_wallet_ledger_bucket")
        ),
        sa.CheckConstraint(
            "type IN ('TOPUP', 'BONUS', 'SPEND', 'REFUND', 'REVERSAL')",
            name=op.f("ck_wallet_ledger_type"),
        ),
        sa.CheckConstraint("amount_fen <> 0", name=op.f("ck_wallet_ledger_amount_non_zero")),
        sa.CheckConstraint(
            "balance_after_fen >= 0", name=op.f("ck_wallet_ledger_balance_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["mbr.wallet_account.id"],
            name=op.f("fk_wallet_ledger_account_id_wallet_account"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wallet_ledger")),
        sa.UniqueConstraint("idempotency_key", "bucket", name="uq_wallet_ledger_key"),
        schema="mbr",
    )
    op.create_index(
        "ix_wallet_ledger_account",
        "wallet_ledger",
        ["account_id", "created_at"],
        unique=False,
        schema="mbr",
    )
    op.create_table(
        "membership",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("benefit_version_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from_day", sa.Date(), nullable=False),
        sa.Column("valid_to_day", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="ACTIVE", nullable=False),
        sa.Column("source_order_id", sa.Uuid(), nullable=True),
        sa.Column("suspended_reason", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUSPENDED', 'REFUNDED')", name=op.f("ck_membership_status")
        ),
        sa.CheckConstraint(
            "valid_from_day <= valid_to_day", name=op.f("ck_membership_valid_range")
        ),
        sa.ForeignKeyConstraint(
            ["benefit_version_id"],
            ["mbr.benefit_version.id"],
            name=op.f("fk_membership_benefit_version_id_benefit_version"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["mbr.membership_product.id"],
            name=op.f("fk_membership_product_id_membership_product"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership")),
        sa.UniqueConstraint("source_order_id", name="uq_membership_source_order"),
        schema="mbr",
    )
    op.create_index(
        "ix_membership_user", "membership", ["user_id", "valid_to_day"], unique=False, schema="mbr"
    )
    op.create_table(
        "entitlement_redemption",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("seat_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("amount_fen", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount_fen >= 0", name=op.f("ck_entitlement_redemption_amount_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["mbr.membership.id"],
            name=op.f("fk_entitlement_redemption_membership_id_membership"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entitlement_redemption")),
        sa.UniqueConstraint("membership_id", "order_id", "seat_id", name="uq_redemption"),
        schema="mbr",
    )
    op.create_index(
        "ix_redemption_day",
        "entitlement_redemption",
        ["membership_id", "business_day"],
        unique=False,
        schema="mbr",
    )


def downgrade() -> None:
    op.drop_index("ix_redemption_day", table_name="entitlement_redemption", schema="mbr")
    op.drop_table("entitlement_redemption", schema="mbr")
    op.drop_index("ix_membership_user", table_name="membership", schema="mbr")
    op.drop_table("membership", schema="mbr")
    op.drop_index("ix_wallet_ledger_account", table_name="wallet_ledger", schema="mbr")
    op.drop_table("wallet_ledger", schema="mbr")
    op.drop_table("benefit_version", schema="mbr")
    op.drop_table("wallet_account", schema="mbr")
    op.drop_index("ix_student_user", table_name="student_verification", schema="mbr")
    op.drop_table("student_verification", schema="mbr")
    op.drop_table("membership_product", schema="mbr")
    op.execute("DROP SCHEMA IF EXISTS mbr")
