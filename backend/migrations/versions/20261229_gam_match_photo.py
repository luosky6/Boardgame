"""gam_match_photo：对局的结算照片（S35 §4.5，GAM-18）

只新增一张表，旧数据不变。降级会删掉所有结算照片，对局本身不受影响。

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-29 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0077"
down_revision: str | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "match_photo",
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["gam.game_match.id"],
            name=op.f("fk_match_photo_match_id_game_match"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("match_id", name=op.f("pk_match_photo")),
        schema="gam",
    )


def downgrade() -> None:
    op.drop_table("match_photo", schema="gam")
