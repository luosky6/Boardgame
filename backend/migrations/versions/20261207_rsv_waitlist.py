"""rsv_waitlist：等位号（S12a spec §6）

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-07 02:31:48.092157
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "waitlist_ticket",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("party_size", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("call_deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", sa.String(length=16), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "end_reason IS NULL OR end_reason IN ('TIMEOUT', 'SKIPPED', 'DAY_END', 'USER', 'STAFF', 'USER_DELETED', 'SEATED')",
            name=op.f("ck_waitlist_ticket_end_reason"),
        ),
        sa.CheckConstraint(
            "status IN ('WAITING', 'CALLED', 'SEATED', 'EXPIRED', 'CANCELLED')",
            name=op.f("ck_waitlist_ticket_status"),
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_waitlist_ticket_number_positive")),
        sa.CheckConstraint("party_size >= 1", name=op.f("ck_waitlist_ticket_party_size_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_waitlist_ticket")),
        sa.UniqueConstraint("store_id", "business_day", "number", name="uq_waitlist_ticket_number"),
        schema="rsv",
    )
    op.create_index(
        "ix_waitlist_ticket_day",
        "waitlist_ticket",
        ["store_id", "business_day", "status"],
        unique=False,
        schema="rsv",
    )
    op.create_index(
        "uq_waitlist_ticket_active_user",
        "waitlist_ticket",
        ["user_id"],
        unique=True,
        schema="rsv",
        postgresql_where=sa.text("status IN ('WAITING', 'CALLED')"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_waitlist_ticket_active_user",
        table_name="waitlist_ticket",
        schema="rsv",
        postgresql_where=sa.text("status IN ('WAITING', 'CALLED')"),
    )
    op.drop_index("ix_waitlist_ticket_day", table_name="waitlist_ticket", schema="rsv")
    op.drop_table("waitlist_ticket", schema="rsv")
