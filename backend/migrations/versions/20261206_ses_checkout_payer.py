"""ses_checkout_payer：结账单记录付款人（会员价按付款人算，S5b）

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-06 05:43:34.452367
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("checkout", sa.Column("payer_user_id", sa.Uuid(), nullable=True), schema="ses")


def downgrade() -> None:
    op.drop_column("checkout", "payer_user_id", schema="ses")
