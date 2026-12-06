"""ops_device：异常类型加 DEVICE_OFFLINE（IoT I0 spec §7）

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-07 08:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = (
    "type IN ('DEBT', 'BAD_DEBT', 'OVERTIME_SEAT', 'PAYMENT_MISMATCH', 'PAID_ON_VOID',"
    " 'RENTAL_OVERDUE')"
)
_NEW = (
    "type IN ('DEBT', 'BAD_DEBT', 'OVERTIME_SEAT', 'PAYMENT_MISMATCH', 'PAID_ON_VOID',"
    " 'RENTAL_OVERDUE', 'DEVICE_OFFLINE')"
)


def _apply(cond: str) -> None:
    op.drop_constraint(
        op.f("ck_exception_case_type"), "exception_case", schema="ops", type_="check"
    )
    op.create_check_constraint("type", "exception_case", cond, schema="ops")


def upgrade() -> None:
    _apply(_NEW)


def downgrade() -> None:
    op.execute("DELETE FROM ops.exception_case WHERE type = 'DEVICE_OFFLINE'")
    _apply(_OLD)
