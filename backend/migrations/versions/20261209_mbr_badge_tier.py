"""mbr_badge_tier：徽章分三级（S18，MBR-11）——已获得徽章记录级别和升级时间

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-09 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_badge",
        sa.Column("tier", sa.SmallInteger(), server_default="1", nullable=False),
        schema="mbr",
    )
    op.add_column(
        "user_badge",
        sa.Column("tier_awarded_at", sa.DateTime(timezone=True), nullable=True),
        schema="mbr",
    )
    # 已有记录都是一级，升级时间就是获得时间
    op.execute("UPDATE mbr.user_badge SET tier_awarded_at = awarded_at")
    op.alter_column("user_badge", "tier_awarded_at", nullable=False, schema="mbr")


def downgrade() -> None:
    op.drop_column("user_badge", "tier_awarded_at", schema="mbr")
    op.drop_column("user_badge", "tier", schema="mbr")
