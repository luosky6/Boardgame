"""rul_build_whole：建库时标明扩展、中英文规则书二选一（S29，RUL-07、AGT-10）

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-23 23:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "rule_build",
        sa.Column("exts", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        schema="rul",
    )
    op.add_column("rule_build", sa.Column("comparison", postgresql.JSONB()), schema="rul")
    op.add_column("rule_build", sa.Column("book", sa.String(length=8)), schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_build_book"), "rule_build", "book IN ('ZH', 'OTHER')", schema="rul"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_rule_build_book"), "rule_build", schema="rul")
    op.drop_column("rule_build", "book", schema="rul")
    op.drop_column("rule_build", "comparison", schema="rul")
    op.drop_column("rule_build", "exts", schema="rul")
