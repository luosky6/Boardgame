"""ops_rental：异常类型加 RENTAL_OVERDUE（S12b spec §6）

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-07 03:20:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW = (
    "type IN ('DEBT', 'BAD_DEBT', 'OVERTIME_SEAT', 'PAYMENT_MISMATCH', 'PAID_ON_VOID',"
    " 'RENTAL_OVERDUE')"
)
_OLD = "type IN ('DEBT', 'BAD_DEBT', 'OVERTIME_SEAT', 'PAYMENT_MISMATCH', 'PAID_ON_VOID')"


def _apply(cond: str) -> None:
    op.drop_constraint(
        op.f("ck_exception_case_type"), "exception_case", schema="ops", type_="check"
    )
    op.create_check_constraint("type", "exception_case", cond, schema="ops")


def upgrade() -> None:
    _apply(_NEW)


def downgrade() -> None:
    _apply(_OLD)
