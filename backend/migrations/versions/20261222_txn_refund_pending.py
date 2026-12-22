"""txn_refund_pending：处理中的退款记查询时间；点单数量上限放宽到 999（S28e，TXN-08、TXN-04）

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-22 23:59:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QTY = "ck_pending_charge_qty_range"


def upgrade() -> None:
    op.drop_constraint(op.f(QTY), "pending_charge", schema="txn", type_="check")
    op.create_check_constraint(op.f(QTY), "pending_charge", "qty BETWEEN 1 AND 999", schema="txn")
    op.add_column("refund", sa.Column("checked_at", sa.DateTime(timezone=True)), schema="txn")
    op.create_index(
        "ix_refund_pending",
        "refund",
        ["checked_at"],
        schema="txn",
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index("ix_refund_pending", "refund", schema="txn")
    op.drop_column("refund", "checked_at", schema="txn")
    op.drop_constraint(op.f(QTY), "pending_charge", schema="txn", type_="check")
    # 已有的超过 99 件的点单保留，只约束之后的写入
    op.create_check_constraint(
        op.f(QTY),
        "pending_charge",
        "qty BETWEEN 1 AND 99",
        schema="txn",
        postgresql_not_valid=True,
    )
