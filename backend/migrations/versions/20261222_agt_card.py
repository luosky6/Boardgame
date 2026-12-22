"""agt_card：门店助手的待确认卡片（S27b，AGT-03）；agt_turn 加本轮卡片数

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-22 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agt_card",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("subject_key", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=24), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("display", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("result", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PROPOSED', 'CONFIRMED', 'CANCELLED')", name=op.f("ck_agt_card_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agt_card")),
        schema="agt",
    )
    op.create_index("ix_agt_card_turn", "agt_card", ["store_id", "turn_id"], schema="agt")
    op.add_column(
        "agt_turn",
        sa.Column("cards", sa.Integer(), server_default=sa.text("0"), nullable=False),
        schema="agt",
    )


def downgrade() -> None:
    op.drop_column("agt_turn", "cards", schema="agt")
    op.drop_index("ix_agt_card_turn", table_name="agt_card", schema="agt")
    op.drop_table("agt_card", schema="agt")
