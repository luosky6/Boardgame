"""rsv_drop_waitlist：撤掉等位功能，删除等位号表（2026-12-07 用户决定，RSV-11 取消）

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-07 02:58:23.253947
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 索引随表一起删除
    op.drop_table("waitlist_ticket", schema="rsv")


def downgrade() -> None:
    op.create_table(
        "waitlist_ticket",
        sa.Column("id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("store_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("business_day", sa.DATE(), autoincrement=False, nullable=False),
        sa.Column("number", sa.INTEGER(), autoincrement=False, nullable=False),
        sa.Column("user_id", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column("party_size", sa.INTEGER(), autoincrement=False, nullable=False),
        sa.Column("note", sa.VARCHAR(length=32), autoincrement=False, nullable=True),
        sa.Column("status", sa.VARCHAR(length=16), autoincrement=False, nullable=False),
        sa.Column(
            "called_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True
        ),
        sa.Column(
            "call_deadline_at",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column(
            "ended_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True
        ),
        sa.Column("end_reason", sa.VARCHAR(length=16), autoincrement=False, nullable=True),
        sa.Column("created_by", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column(
            "created_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=False
        ),
        sa.Column(
            "version",
            sa.INTEGER(),
            server_default=sa.text("1"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "end_reason IS NULL OR (end_reason::text = ANY (ARRAY['TIMEOUT'::character varying, 'SKIPPED'::character varying, 'DAY_END'::character varying, 'USER'::character varying, 'STAFF'::character varying, 'USER_DELETED'::character varying, 'SEATED'::character varying]::text[]))",
            name=op.f("ck_waitlist_ticket_end_reason"),
        ),
        sa.CheckConstraint(
            "status::text = ANY (ARRAY['WAITING'::character varying, 'CALLED'::character varying, 'SEATED'::character varying, 'EXPIRED'::character varying, 'CANCELLED'::character varying]::text[])",
            name=op.f("ck_waitlist_ticket_status"),
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_waitlist_ticket_number_positive")),
        sa.CheckConstraint("party_size >= 1", name=op.f("ck_waitlist_ticket_party_size_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_waitlist_ticket")),
        sa.UniqueConstraint(
            "store_id",
            "business_day",
            "number",
            name=op.f("uq_waitlist_ticket_number"),
            postgresql_include=[],
            postgresql_nulls_not_distinct=False,
        ),
        schema="rsv",
    )
    op.create_index(
        op.f("uq_waitlist_ticket_active_user"),
        "waitlist_ticket",
        ["user_id"],
        unique=True,
        schema="rsv",
        postgresql_where="((status)::text = ANY ((ARRAY['WAITING'::character varying, 'CALLED'::character varying])::text[]))",
    )
    op.create_index(
        op.f("ix_waitlist_ticket_day"),
        "waitlist_ticket",
        ["store_id", "business_day", "status"],
        unique=False,
        schema="rsv",
    )
