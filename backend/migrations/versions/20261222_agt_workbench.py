"""agt_workbench：店长工作台（S27d，AGT-08）：会话、条目、文件、后台任务；轮次和卡片挂到会话

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-22 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "agt_session",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("owner_staff_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("last_used_at", TS, nullable=False),
        sa.Column("archived_at", TS, nullable=True),
        sa.Column("holder", sa.String(length=36), nullable=True),
        sa.Column("held_at", TS, nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_session")),
        schema="agt",
    )
    op.create_index(
        "ix_agt_session_owner",
        "agt_session",
        ["store_id", "owner_staff_id", "last_used_at"],
        schema="agt",
    )
    op.create_table(
        "agt_entry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_entry")),
        sa.UniqueConstraint("session_id", "seq", name=op.f("uq_agt_entry_session_id_seq")),
        schema="agt",
    )
    op.create_index("ix_agt_entry_turn", "agt_entry", ["turn_id"], schema="agt")
    op.create_table(
        "agt_file",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("owner_staff_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("mime", sa.String(length=80), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("path", sa.String(length=200), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_file")),
        schema="agt",
    )
    op.create_index("ix_agt_file_session", "agt_file", ["session_id"], schema="agt")
    op.create_table(
        "agt_job",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("owner_staff_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("progress", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("step_text", sa.String(length=80), nullable=True),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.String(length=64), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("heartbeat_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("seen_at", TS, nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED')",
            name=op.f("ck_agt_job_status"),
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name=op.f("ck_agt_job_progress")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_job")),
        schema="agt",
    )
    op.create_index(
        "ix_agt_job_owner", "agt_job", ["store_id", "owner_staff_id", "created_at"], schema="agt"
    )
    op.create_index("ix_agt_job_status", "agt_job", ["status"], schema="agt")
    op.add_column("agt_turn", sa.Column("session_id", sa.Uuid(), nullable=True), schema="agt")
    op.add_column("agt_card", sa.Column("session_id", sa.Uuid(), nullable=True), schema="agt")


def downgrade() -> None:
    op.drop_column("agt_card", "session_id", schema="agt")
    op.drop_column("agt_turn", "session_id", schema="agt")
    op.drop_index("ix_agt_job_status", table_name="agt_job", schema="agt")
    op.drop_index("ix_agt_job_owner", table_name="agt_job", schema="agt")
    op.drop_table("agt_job", schema="agt")
    op.drop_index("ix_agt_file_session", table_name="agt_file", schema="agt")
    op.drop_table("agt_file", schema="agt")
    op.drop_index("ix_agt_entry_turn", table_name="agt_entry", schema="agt")
    op.drop_table("agt_entry", schema="agt")
    op.drop_index("ix_agt_session_owner", table_name="agt_session", schema="agt")
    op.drop_table("agt_session", schema="agt")
