"""txn_rental：订单来源加 RENTAL_DEPOSIT、RENTAL_FEE，订单行加 RENTAL（S12b spec §6）

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-07 03:20:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = {
    ("sales_order", "ck_sales_order_source_type"): (
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF', 'MEMBERSHIP', 'TOPUP', 'PRODUCT',"
        " 'RSV_DEPOSIT', 'RENTAL_DEPOSIT', 'RENTAL_FEE')",
        "source_type IN ('CHECKOUT', 'SEAT_DEBT', 'WRITE_OFF', 'MEMBERSHIP', 'TOPUP', 'PRODUCT',"
        " 'RSV_DEPOSIT')",
    ),
    ("order_line", "ck_order_line_kind"): (
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT', 'DEPOSIT', 'PROMOTION', 'COUPON',"
        " 'RENTAL')",
        "kind IN ('SEAT_TIME', 'ADJUSTMENT', 'MEMBERSHIP', 'TOPUP', 'REDEMPTION',"
        " 'WALLET_DISCOUNT', 'PRODUCT', 'MEMBER_DISCOUNT', 'DEPOSIT', 'PROMOTION', 'COUPON')",
    ),
    ("order_line", "ck_order_line_amount_sign"): (
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT', 'DEPOSIT', 'RENTAL')"
        " AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT',"
        " 'PROMOTION') AND amount_fen <= 0) OR kind IN ('COUPON')",
        "(kind IN ('SEAT_TIME', 'MEMBERSHIP', 'TOPUP', 'PRODUCT', 'DEPOSIT') AND amount_fen >= 0)"
        " OR (kind IN ('ADJUSTMENT', 'REDEMPTION', 'WALLET_DISCOUNT', 'MEMBER_DISCOUNT',"
        " 'PROMOTION') AND amount_fen <= 0) OR kind IN ('COUPON')",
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
