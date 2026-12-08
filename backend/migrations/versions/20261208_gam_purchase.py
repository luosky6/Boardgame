"""gam_purchase：库存采购信息（S17，GAM-16）

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-08 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNELS = "('ONLINE', 'STORE', 'CROWDFUND', 'SECONDHAND', 'GIFT', 'OTHER')"


def upgrade() -> None:
    op.add_column("game_copy", sa.Column("purchase_price_fen", sa.Integer()), schema="gam")
    op.add_column("game_copy", sa.Column("purchased_on", sa.Date()), schema="gam")
    op.add_column("game_copy", sa.Column("purchase_channel", sa.String(16)), schema="gam")
    op.create_check_constraint(
        "purchase_price",
        "game_copy",
        "purchase_price_fen IS NULL OR purchase_price_fen >= 0",
        schema="gam",
    )
    op.create_check_constraint(
        "purchase_channel",
        "game_copy",
        f"purchase_channel IS NULL OR purchase_channel IN {CHANNELS}",
        schema="gam",
    )


def downgrade() -> None:
    op.drop_constraint("ck_game_copy_purchase_channel", "game_copy", schema="gam")
    op.drop_constraint("ck_game_copy_purchase_price", "game_copy", schema="gam")
    op.drop_column("game_copy", "purchase_channel", schema="gam")
    op.drop_column("game_copy", "purchased_on", schema="gam")
    op.drop_column("game_copy", "purchase_price_fen", schema="gam")
