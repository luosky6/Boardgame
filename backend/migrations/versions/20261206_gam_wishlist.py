"""gam_wishlist：想玩清单（S10b，GAM-12）

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-06 21:45:05.918483
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wishlist",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "available_notified", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["title_id"], ["gam.game_title.id"], name=op.f("fk_wishlist_title_id_game_title")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wishlist")),
        sa.UniqueConstraint(
            "store_id", "user_id", "title_id", name=op.f("uq_wishlist_store_id_user_id_title_id")
        ),
        schema="gam",
    )
    op.create_index("ix_wishlist_title", "wishlist", ["title_id"], unique=False, schema="gam")


def downgrade() -> None:
    op.drop_index("ix_wishlist_title", table_name="wishlist", schema="gam")
    op.drop_table("wishlist", schema="gam")
