"""txn_coupon_source_code：券加「来源说明码 + 参数」，前端按码翻译（S22）

系统发券（积分兑换、自动化运营）的来源说明原来只有中文句（coupon.reason）。新增两列都可空 / 有默认值，
旧券码为空，前端回退翻译中文原文；reason 保留，内容不变。coupon 表不是只追加表，无触发器影响。

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-15 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coupon", sa.Column("source_code", sa.String(length=32), nullable=True), schema="txn"
    )
    op.add_column(
        "coupon",
        sa.Column(
            "source_params",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        schema="txn",
    )


def downgrade() -> None:
    op.drop_column("coupon", "source_params", schema="txn")
    op.drop_column("coupon", "source_code", schema="txn")
