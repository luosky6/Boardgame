"""gam_player_counts：作品加最佳人数、区间里不支持的人数（GAM-01）

两列都默认空数组，旧数据不变，由店长填写、从集石填表或种子数据补上。

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-26 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("best_players", "skip_players")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column(
            "game_title",
            sa.Column(
                name,
                postgresql.ARRAY(sa.Integer()),
                server_default=sa.text("'{}'::integer[]"),
                nullable=False,
            ),
            schema="gam",
        )


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("game_title", name, schema="gam")
