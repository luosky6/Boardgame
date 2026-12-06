"""dat_channels：获客渠道、营销活动、新用户来源（S13a spec §6，DAT-03）

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-07 03:36:30.284338
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "campaign",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaign")),
        schema="dat",
    )
    op.create_table(
        "channel",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.ForeignKeyConstraint(
            ["campaign_id"], ["dat.campaign.id"], name=op.f("fk_channel_campaign_id_campaign")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel")),
        sa.UniqueConstraint("store_id", "code", name="uq_channel_code"),
        schema="dat",
    )
    op.create_table(
        "acquisition",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=True),
        sa.Column("attributed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["channel_id"], ["dat.channel.id"], name=op.f("fk_acquisition_channel_id_channel")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_acquisition")),
        schema="dat",
    )
    op.create_index(
        "ix_acquisition_store_at",
        "acquisition",
        ["store_id", "attributed_at"],
        unique=False,
        schema="dat",
    )
    op.create_index(
        "ix_acquisition_channel",
        "acquisition",
        ["channel_id", "attributed_at"],
        unique=False,
        schema="dat",
    )


def downgrade() -> None:
    op.drop_index("ix_acquisition_channel", table_name="acquisition", schema="dat")
    op.drop_index("ix_acquisition_store_at", table_name="acquisition", schema="dat")
    op.drop_table("acquisition", schema="dat")
    op.drop_table("channel", schema="dat")
    op.drop_table("campaign", schema="dat")
