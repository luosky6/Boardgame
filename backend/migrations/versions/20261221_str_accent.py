"""str_accent：门店全局强调色（S25，PLT-10），默认靛蓝，已有门店外观不变

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-21 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "store",
        sa.Column("accent", sa.String(length=16), server_default="indigo", nullable=False),
        schema="str",
    )


def downgrade() -> None:
    op.drop_column("store", "accent", schema="str")
