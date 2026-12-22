"""ops_refund_failed：异常类型加 REFUND_FAILED，数据字典加对应名称（S28e，TXN-08、OPS-09）

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-22 23:59:30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPES = (
    "'DEBT', 'BAD_DEBT', 'OVERTIME_SEAT', 'PAYMENT_MISMATCH', 'PAID_ON_VOID',"
    " 'RENTAL_OVERDUE', 'DEVICE_OFFLINE'"
)


def _apply(types: str) -> None:
    op.drop_constraint(
        op.f("ck_exception_case_type"), "exception_case", schema="ops", type_="check"
    )
    op.create_check_constraint("type", "exception_case", f"type IN ({types})", schema="ops")


def upgrade() -> None:
    _apply(f"{_TYPES}, 'REFUND_FAILED'")
    op.execute(
        "INSERT INTO plt.sys_dict_data"
        " (type_code, value, label, label_en, label_ja, sort, is_system)"
        " VALUES ('ops.exception_type', 'REFUND_FAILED', '退款失败', 'Refund failed',"
        " '返金失敗', 80, true)"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM plt.sys_dict_data"
        " WHERE type_code = 'ops.exception_type' AND value = 'REFUND_FAILED'"
    )
    op.execute("DELETE FROM ops.exception_case WHERE type = 'REFUND_FAILED'")
    _apply(_TYPES)
