"""rul_figure：规则书里没读到的图表（S24c，RUL-07）

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-23 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "rule_page",
        sa.Column("regions", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        schema="rul",
    )
    op.create_table(
        "rule_figure",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("doc", sa.String(length=32), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("box", postgresql.JSONB(), nullable=False),
        sa.Column("is_table", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=True),
        sa.CheckConstraint("status IN ('ADDED', 'DONE')", name=op.f("ck_rule_figure_status")),
        sa.ForeignKeyConstraint(
            ["kb_id"],
            ["rul.rule_kb.id"],
            name=op.f("fk_rule_figure_kb_id_rule_kb"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_figure")),
        sa.UniqueConstraint("kb_id", "position", name=op.f("uq_rule_figure_kb_id_position")),
        schema="rul",
    )


def downgrade() -> None:
    op.drop_table("rule_figure", schema="rul")
    op.drop_column("rule_page", "regions", schema="rul")
