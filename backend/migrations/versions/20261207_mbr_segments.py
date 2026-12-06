"""S13b：顾客画像、分群刷新、自动化规则与执行记录（MBR-09/10）。

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-07 06:14:16.055449
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "automation_rule",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("member_filter", sa.String(length=16), nullable=False),
        sa.Column("min_m", sa.Integer(), nullable=False),
        sa.Column("coupon_template_id", sa.Uuid(), nullable=True),
        sa.Column("message", sa.String(length=60), nullable=True),
        sa.Column("cooldown_days", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "member_filter IN ('ALL', 'MEMBER', 'NON_MEMBER')",
            name=op.f("ck_automation_rule_member_filter"),
        ),
        sa.CheckConstraint(
            "stage IN ('NEVER', 'NEW', 'ACTIVE', 'DORMANT', 'LOST')",
            name=op.f("ck_automation_rule_stage"),
        ),
        sa.CheckConstraint(
            "cooldown_days BETWEEN 1 AND 365", name=op.f("ck_automation_rule_cooldown")
        ),
        sa.CheckConstraint(
            "coupon_template_id IS NOT NULL OR message IS NOT NULL",
            name=op.f("ck_automation_rule_has_action"),
        ),
        sa.CheckConstraint("min_m BETWEEN 0 AND 3", name=op.f("ck_automation_rule_min_m")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_automation_rule")),
        schema="mbr",
    )
    op.create_table(
        "customer_profile",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("stage_since", sa.Date(), nullable=False),
        sa.Column("first_visit_day", sa.Date(), nullable=True),
        sa.Column("last_visit_day", sa.Date(), nullable=True),
        sa.Column("visit_days", sa.Integer(), nullable=False),
        sa.Column("spend_fen", sa.Integer(), nullable=False),
        sa.Column("r", sa.Integer(), nullable=False),
        sa.Column("f", sa.Integer(), nullable=False),
        sa.Column("m", sa.Integer(), nullable=False),
        sa.Column("segment", sa.String(length=16), nullable=False),
        sa.Column("is_member", sa.Boolean(), nullable=False),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "segment IN ('VALUE', 'RETAIN', 'POTENTIAL', 'GENERAL', 'NONE')",
            name=op.f("ck_customer_profile_segment"),
        ),
        sa.CheckConstraint(
            "stage IN ('NEVER', 'NEW', 'ACTIVE', 'DORMANT', 'LOST')",
            name=op.f("ck_customer_profile_stage"),
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_customer_profile")),
        schema="mbr",
    )
    op.create_index(
        "ix_customer_profile_stage",
        "customer_profile",
        ["store_id", "stage"],
        unique=False,
        schema="mbr",
    )
    op.create_table(
        "segment_refresh",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("users", sa.Integer(), nullable=False),
        sa.Column("triggered", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("store_id", name=op.f("pk_segment_refresh")),
        schema="mbr",
    )
    op.create_table(
        "automation_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("run_day", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("coupon_id", sa.Uuid(), nullable=True),
        sa.Column("notified", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('DONE', 'SKIPPED')", name=op.f("ck_automation_run_status")),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["mbr.automation_rule.id"],
            name=op.f("fk_automation_run_rule_id_automation_rule"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_automation_run")),
        sa.UniqueConstraint("rule_id", "user_id", "run_day", name="uq_automation_run"),
        schema="mbr",
    )
    op.create_index(
        "ix_automation_run_store_at",
        "automation_run",
        ["store_id", "created_at"],
        unique=False,
        schema="mbr",
    )


def downgrade() -> None:
    op.drop_index("ix_automation_run_store_at", table_name="automation_run", schema="mbr")
    op.drop_table("automation_run", schema="mbr")
    op.drop_table("segment_refresh", schema="mbr")
    op.drop_index("ix_customer_profile_stage", table_name="customer_profile", schema="mbr")
    op.drop_table("customer_profile", schema="mbr")
    op.drop_table("automation_rule", schema="mbr")
