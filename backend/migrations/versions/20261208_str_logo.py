"""str_logo：门店 logo（店长后台上传，替换占位标）

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-08 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "store", sa.Column("logo_mime", sa.String(length=32), nullable=True), schema="str"
    )
    op.add_column("store", sa.Column("logo_data", sa.LargeBinary(), nullable=True), schema="str")
    op.add_column(
        "store",
        sa.Column("logo_version", sa.Integer(), server_default="0", nullable=False),
        schema="str",
    )


def downgrade() -> None:
    op.drop_column("store", "logo_version", schema="str")
    op.drop_column("store", "logo_data", schema="str")
    op.drop_column("store", "logo_mime", schema="str")
