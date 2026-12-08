"""gam_arrival_rating：作品到店状态、顾客评分（S16 spec §2、§4）

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-08 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "game_title",
        sa.Column("arrival_status", sa.String(length=16), server_default="ARRIVED", nullable=False),
        schema="gam",
    )
    op.add_column("game_title", sa.Column("ship_on", sa.Date(), nullable=True), schema="gam")
    op.add_column(
        "game_title", sa.Column("ship_precision", sa.String(length=8), nullable=True), schema="gam"
    )
    op.add_column("game_title", sa.Column("arrived_on", sa.Date(), nullable=True), schema="gam")
    op.create_check_constraint(
        op.f("ck_game_title_arrival_status"),
        "game_title",
        "arrival_status IN ('ARRIVED', 'CROWDFUNDING', 'IN_TRANSIT')",
        schema="gam",
    )
    op.create_check_constraint(
        op.f("ck_game_title_ship_precision"),
        "game_title",
        "ship_precision IS NULL OR ship_precision IN ('MONTH', 'DAY')",
        schema="gam",
    )
    op.create_check_constraint(
        op.f("ck_game_title_ship"),
        "game_title",
        "(ship_on IS NULL) = (ship_precision IS NULL)",
        schema="gam",
    )
    op.create_table(
        "title_rating",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name=op.f("ck_title_rating_stars")),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["gam.game_title.id"],
            name=op.f("fk_title_rating_title_id_game_title"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_title_rating")),
        sa.UniqueConstraint(
            "store_id",
            "title_id",
            "user_id",
            name=op.f("uq_title_rating_store_id_title_id_user_id"),
        ),
        schema="gam",
    )
    op.create_index("ix_title_rating_user", "title_rating", ["user_id"], schema="gam")


def downgrade() -> None:
    op.drop_index("ix_title_rating_user", table_name="title_rating", schema="gam")
    op.drop_table("title_rating", schema="gam")
    op.drop_constraint("ck_game_title_ship", "game_title", schema="gam")
    op.drop_constraint("ck_game_title_ship_precision", "game_title", schema="gam")
    op.drop_constraint("ck_game_title_arrival_status", "game_title", schema="gam")
    for col in ("arrived_on", "ship_precision", "ship_on", "arrival_status"):
        op.drop_column("game_title", col, schema="gam")
