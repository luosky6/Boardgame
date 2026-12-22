"""rul_whole_book：规则库格式、二次核对结果和用量（S29，RUL-01、RUL-07）

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-23 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 已有的规则库都是旧格式，继续走旧流程
    op.add_column(
        "rule_kb",
        sa.Column("format", sa.String(length=8), server_default=sa.text("'CHUNK'"), nullable=False),
        schema="rul",
    )
    op.create_check_constraint(
        op.f("ck_rule_kb_format"), "rule_kb", "format IN ('CHUNK', 'WHOLE')", schema="rul"
    )
    op.add_column("qa_message", sa.Column("review", sa.String(length=8)), schema="rul")
    op.add_column("qa_message", sa.Column("tokens_in", sa.Integer()), schema="rul")
    op.add_column("qa_message", sa.Column("tokens_cached", sa.Integer()), schema="rul")


def downgrade() -> None:
    op.drop_column("qa_message", "tokens_cached", schema="rul")
    op.drop_column("qa_message", "tokens_in", schema="rul")
    op.drop_column("qa_message", "review", schema="rul")
    op.drop_constraint(op.f("ck_rule_kb_format"), "rule_kb", schema="rul", type_="check")
    op.drop_column("rule_kb", "format", schema="rul")
