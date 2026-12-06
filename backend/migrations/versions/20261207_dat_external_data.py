"""S13d 外部数据：天气、校历（DAT-09）

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-07 06:39:23.070784
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "school_period",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("start_day", sa.Date(), nullable=False),
        sa.Column("end_day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_period")),
        schema="dat",
    )
    op.create_index(
        "ix_school_period_store",
        "school_period",
        ["store_id", "start_day"],
        unique=False,
        schema="dat",
    )
    op.create_table(
        "weather_day",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("temp_high", sa.Integer(), nullable=True),
        sa.Column("temp_low", sa.Integer(), nullable=True),
        sa.Column("precipitation", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weather_day")),
        sa.UniqueConstraint("store_id", "day", name="uq_weather_day"),
        schema="dat",
    )


def downgrade() -> None:
    op.drop_table("weather_day", schema="dat")
    op.drop_index("ix_school_period_store", table_name="school_period", schema="dat")
    op.drop_table("school_period", schema="dat")
