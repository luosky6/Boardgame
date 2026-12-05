"""str_quote_hold：门店结账报价保留分钟数（core-flow R12）

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06 03:42:19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "store",
        sa.Column("quote_hold_minutes", sa.Integer(), server_default="10", nullable=False),
        schema="str",
    )

    op.create_check_constraint(
        op.f("ck_store_quote_hold_minutes"),
        "store",
        "quote_hold_minutes BETWEEN 1 AND 120",
        schema="str",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_store_quote_hold_minutes"), "store", schema="str", type_="check")
    op.drop_column("store", "quote_hold_minutes", schema="str")
