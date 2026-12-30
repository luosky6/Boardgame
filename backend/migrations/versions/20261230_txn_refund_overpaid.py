"""txn_refund_overpaid：退款记下其中退多收的部分，订单记合计（S51，TXN-08）

回填沿用原来的口径：先退的先算多收，多收的部分用完后算正常退款。
没付清的充值、会员卡、商品、押金和作废订单，收到的钱全部算多收。

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-30 15:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refund",
        sa.Column("overpaid_fen", sa.Integer(), server_default="0", nullable=False),
        schema="txn",
    )
    op.add_column(
        "sales_order",
        sa.Column("overpaid_refunded_fen", sa.Integer(), server_default="0", nullable=False),
        schema="txn",
    )
    op.execute(
        """
        WITH excess AS (
            SELECT id, greatest(paid_fen - CASE
                WHEN status = 'PAID'
                  OR (source_type IN ('CHECKOUT', 'SEAT_DEBT', 'RENTAL_FEE')
                      AND status IN ('QUOTED', 'OUTSTANDING'))
                THEN total_fen ELSE 0 END, 0) AS fen
            FROM txn.sales_order WHERE overpaid
        ), running AS (
            SELECT r.id, r.amount_fen, e.fen,
                   sum(r.amount_fen) OVER (
                       PARTITION BY r.order_id ORDER BY r.created_at, r.id
                   ) - r.amount_fen AS before
            FROM txn.refund r JOIN excess e ON e.id = r.order_id
            WHERE r.status IN ('PENDING', 'SUCCEEDED')
        )
        UPDATE txn.refund r
        SET overpaid_fen = least(greatest(g.fen - g.before, 0), g.amount_fen)
        FROM running g WHERE g.id = r.id
        """
    )
    op.execute(
        """
        UPDATE txn.sales_order o SET overpaid_refunded_fen = s.fen
        FROM (SELECT order_id, sum(overpaid_fen) AS fen FROM txn.refund
              WHERE status = 'SUCCEEDED' GROUP BY order_id) s
        WHERE s.order_id = o.id AND s.fen > 0
        """
    )
    op.create_check_constraint(
        op.f("ck_refund_overpaid_range"),
        "refund",
        "overpaid_fen >= 0 AND overpaid_fen <= amount_fen",
        schema="txn",
    )
    op.create_check_constraint(
        op.f("ck_sales_order_overpaid_refunded_range"),
        "sales_order",
        "overpaid_refunded_fen >= 0 AND overpaid_refunded_fen <= refunded_fen",
        schema="txn",
    )


def downgrade() -> None:
    op.drop_column("sales_order", "overpaid_refunded_fen", schema="txn")
    op.drop_column("refund", "overpaid_fen", schema="txn")
