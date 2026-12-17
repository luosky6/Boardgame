"""mbr_run_reason_code：自动化执行记录加「跳过原因码」，前端按码翻译（S22 追加，PLT-09）

跳过原因原来只有中文句（automation_run.reason，取自发券时的 AppError 文字）。新增一列可空，
旧记录码为空，前端回退翻译中文原文；reason 保留，内容不变。

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-17 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "automation_run",
        sa.Column("reason_code", sa.String(length=48), nullable=True),
        schema="mbr",
    )


def downgrade() -> None:
    op.drop_column("automation_run", "reason_code", schema="mbr")
