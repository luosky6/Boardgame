"""agt_init：门店助手（S27a，AGT-01、02、05、06）运行记录、费用账本、本人对话

账本 agt_cost_ledger 只追加：触发器禁止 UPDATE / DELETE（复用 plt.forbid_modification()）。
同一人同时只能有一轮在跑：agt_turn 上 status='RUNNING' 的部分唯一索引。

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-22 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS agt")
    op.create_table(
        "agt_turn",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("subject_kind", sa.String(length=8), nullable=False),
        sa.Column("subject_key", sa.String(length=64), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("route", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("stop_reason", sa.String(length=32), nullable=True),
        sa.Column("steps", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_in", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_cached", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_turn")),
        sa.UniqueConstraint(
            "store_id",
            "subject_key",
            "idempotency_key",
            name=op.f("uq_agt_turn_store_id_subject_key_idempotency_key"),
        ),
        schema="agt",
    )
    op.create_index(
        "uq_agt_turn_running",
        "agt_turn",
        ["store_id", "subject_key"],
        unique=True,
        schema="agt",
        postgresql_where=sa.text("status = 'RUNNING'"),
    )
    op.create_index("ix_agt_turn_day", "agt_turn", ["store_id", "business_day"], schema="agt")
    op.create_table(
        "agt_step",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("tool", sa.String(length=48), nullable=True),
        sa.Column("outcome", sa.String(length=8), nullable=False),
        sa.Column("reason_code", sa.String(length=48), nullable=True),
        sa.Column("duration_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_step")),
        sa.UniqueConstraint("turn_id", "seq", name=op.f("uq_agt_step_turn_id_seq")),
        schema="agt",
    )
    op.create_table(
        "agt_cost_ledger",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("subject_kind", sa.String(length=8), nullable=False),
        sa.Column("subject_key", sa.String(length=64), nullable=False),
        sa.Column("entry", sa.String(length=8), nullable=False),
        sa.Column("amount_micro", sa.BigInteger(), nullable=False),
        sa.Column("ref_type", sa.String(length=16), nullable=False),
        sa.Column("ref_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_micro >= 0", name=op.f("ck_agt_cost_ledger_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_cost_ledger")),
        sa.UniqueConstraint(
            "ref_type", "ref_id", "entry", name=op.f("uq_agt_cost_ledger_ref_type_ref_id_entry")
        ),
        schema="agt",
    )
    op.create_index(
        "ix_agt_cost_ledger_day", "agt_cost_ledger", ["store_id", "business_day"], schema="agt"
    )
    op.execute(
        "CREATE TRIGGER agt_cost_ledger_append_only BEFORE UPDATE OR DELETE ON agt.agt_cost_ledger "
        "FOR EACH ROW EXECUTE FUNCTION plt.forbid_modification()"
    )
    op.create_table(
        "agt_daily_cost",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("subject_key", sa.String(length=64), nullable=False),
        sa.Column("subject_kind", sa.String(length=8), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("settled_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "reserved_micro >= 0 AND settled_micro >= 0",
            name=op.f("ck_agt_daily_cost_non_negative"),
        ),
        sa.PrimaryKeyConstraint(
            "store_id", "business_day", "subject_key", name=op.f("pk_agt_daily_cost")
        ),
        schema="agt",
    )
    op.create_table(
        "agt_message",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_message")),
        schema="agt",
    )
    op.create_index("ix_agt_message_user", "agt_message", ["user_id", "created_at"], schema="agt")


def downgrade() -> None:
    op.drop_index("ix_agt_message_user", table_name="agt_message", schema="agt")
    op.drop_table("agt_message", schema="agt")
    op.drop_table("agt_daily_cost", schema="agt")
    op.execute("DROP TRIGGER IF EXISTS agt_cost_ledger_append_only ON agt.agt_cost_ledger")
    op.drop_index("ix_agt_cost_ledger_day", table_name="agt_cost_ledger", schema="agt")
    op.drop_table("agt_cost_ledger", schema="agt")
    op.drop_table("agt_step", schema="agt")
    op.drop_index("ix_agt_turn_day", table_name="agt_turn", schema="agt")
    op.drop_index("uq_agt_turn_running", table_name="agt_turn", schema="agt")
    op.drop_table("agt_turn", schema="agt")
    op.execute("DROP SCHEMA IF EXISTS agt")
