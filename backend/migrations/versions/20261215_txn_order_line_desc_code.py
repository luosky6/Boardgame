"""txn_order_line_desc_code：订单行加「说明模板码 + 参数」，前端按码翻译（S22）

新增两列都可空/有默认值，不触发订单行的禁止修改触发器；旧行码为空，前端回退显示中文原文。
description 保留，内容不变。

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-15 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_line", sa.Column("desc_code", sa.String(length=32), nullable=True), schema="txn"
    )
    op.add_column(
        "order_line",
        sa.Column(
            "desc_params",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        schema="txn",
    )


def downgrade() -> None:
    op.drop_column("order_line", "desc_params", schema="txn")
    op.drop_column("order_line", "desc_code", schema="txn")
