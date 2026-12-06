"""txn_deposit：预约押金订单来源与订单行类型；订单没收时刻（S7a）

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-06 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = {
    # (表, 约束名): (新条件, 旧条件)
    ("sales_order", "ck_sales_order_source_type"): (
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF', 'MEMBERSHIP', 'TOPUP', 'PRODUCT',"
        " 'RSV_DEPOSIT')",
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF', 'MEMBERSHIP', 'TOPUP', 'PRODUCT')",
    ),
    ("order_line", "ck_order_line_kind"): (
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT', 'DEPOSIT')",
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT')",
    ),
    ("order_line", "ck_order_line_amount_sign"): (
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT', 'DEPOSIT') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT')"
        " AND amount_fen <= 0)",
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT')"
        " AND amount_fen <= 0)",
    ),
}


def _apply(new: bool) -> None:
    for (table, name), (cond_new, cond_old) in _CHECKS.items():
        op.drop_constraint(op.f(name), table, schema="txn", type_="check")
        op.create_check_constraint(
            name.removeprefix(f"ck_{table}_"),
            table,
            cond_new if new else cond_old,
            schema="txn",
        )


def upgrade() -> None:
    op.add_column(
        "sales_order",
        sa.Column("forfeited_at", sa.DateTime(timezone=True), nullable=True),
        schema="txn",
    )
    _apply(True)


def downgrade() -> None:
    _apply(False)
    op.drop_column("sales_order", "forfeited_at", schema="txn")
