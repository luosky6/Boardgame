"""txn_member：订单来源、订单行类型、支付渠道加会员与储值的新值（S5b）

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-06 05:40:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = {
    # (表, 约束名): (新条件, 旧条件)
    ("sales_order", "ck_sales_order_source_type"): (
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF', 'MEMBERSHIP', 'TOPUP')",
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF')",
    ),
    ("order_line", "ck_order_line_kind"): (
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT')",
        "kind IN ('SEAT_TIME', 'ADJUSTMENT')",
    ),
    ("order_line", "ck_order_line_amount_sign"): (
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT') AND amount_fen <= 0)",
        "(kind = 'SEAT_TIME' AND amount_fen >= 0) OR (kind = 'ADJUSTMENT' AND amount_fen <= 0)",
    ),
    ("payment", "ck_payment_channel"): (
        "channel IN ('WECHAT', 'CASH', 'OTHER_OFFLINE', 'WALLET')",
        "channel IN ('WECHAT', 'CASH', 'OTHER_OFFLINE')",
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
    _apply(True)


def downgrade() -> None:
    _apply(False)
