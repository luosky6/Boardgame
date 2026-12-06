"""DAT S9c：数据质量问题 quality_issue（DAT-05）

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06 20:36:25.192098
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_issue",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("ref_type", sa.String(length=16), nullable=False),
        sa.Column("ref_id", sa.String(length=64), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), server_default="OPEN", nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ignore_reason", sa.String(length=200), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_issue")),
        sa.UniqueConstraint("store_id", "kind", "ref_id", name="uq_quality_issue_ref"),
        schema="dat",
    )
    op.create_index(
        "ix_quality_issue_status",
        "quality_issue",
        ["store_id", "status", "first_seen_at"],
        unique=False,
        schema="dat",
    )


def downgrade() -> None:
    op.drop_index("ix_quality_issue_status", table_name="quality_issue", schema="dat")
    op.drop_table("quality_issue", schema="dat")
