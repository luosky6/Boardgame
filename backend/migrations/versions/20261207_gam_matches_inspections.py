"""S13c：对局记录、对局参与者、配件检查任务（GAM-10、GAM-09）。

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-07 06:25:56.818219
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "game_match",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("players", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=100), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("table_session_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440",
            name=op.f("ck_game_match_duration"),
        ),
        sa.CheckConstraint("players BETWEEN 1 AND 20", name=op.f("ck_game_match_players")),
        sa.ForeignKeyConstraint(
            ["title_id"], ["gam.game_title.id"], name=op.f("fk_game_match_title_id_game_title")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_game_match")),
        schema="gam",
    )
    op.create_index(
        "ix_game_match_creator_day",
        "game_match",
        ["created_by", "business_day"],
        unique=False,
        schema="gam",
    )
    op.create_table(
        "match_participant",
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("result", sa.String(length=8), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("is_recorder", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "result IN ('WIN', 'LOSE', 'DRAW', 'NONE')", name=op.f("ck_match_participant_result")
        ),
        sa.CheckConstraint(
            "score IS NULL OR score BETWEEN -9999 AND 99999",
            name=op.f("ck_match_participant_score"),
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["gam.game_match.id"],
            name=op.f("fk_match_participant_match_id_game_match"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("match_id", "user_id", name=op.f("pk_match_participant")),
        schema="gam",
    )
    op.create_index(
        "ix_match_participant_user", "match_participant", ["user_id"], unique=False, schema="gam"
    )
    op.create_table(
        "inspection_task",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("copy_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("uses_at_create", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.String(length=64), nullable=True),
        sa.Column("result", sa.String(length=8), nullable=True),
        sa.Column(
            "missing",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "reason IN ('USAGE', 'AGE', 'MANUAL')", name=op.f("ck_inspection_task_reason")
        ),
        sa.CheckConstraint(
            "result IS NULL OR result IN ('OK', 'MISSING', 'DAMAGED')",
            name=op.f("ck_inspection_task_result"),
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'DONE', 'CANCELLED')", name=op.f("ck_inspection_task_status")
        ),
        sa.ForeignKeyConstraint(
            ["copy_id"],
            ["gam.game_copy.asset_id"],
            name=op.f("fk_inspection_task_copy_id_game_copy"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inspection_task")),
        schema="gam",
    )
    op.create_index(
        "ix_inspection_copy_closed",
        "inspection_task",
        ["copy_id", "closed_at"],
        unique=False,
        schema="gam",
    )
    op.create_index(
        "ix_inspection_store_status",
        "inspection_task",
        ["store_id", "status", "created_at"],
        unique=False,
        schema="gam",
    )
    op.create_index(
        "uq_inspection_open_copy",
        "inspection_task",
        ["copy_id"],
        unique=True,
        schema="gam",
        postgresql_where=sa.text("status = 'OPEN'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_inspection_open_copy",
        table_name="inspection_task",
        schema="gam",
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    op.drop_index("ix_inspection_store_status", table_name="inspection_task", schema="gam")
    op.drop_index("ix_inspection_copy_closed", table_name="inspection_task", schema="gam")
    op.drop_table("inspection_task", schema="gam")
    op.drop_index("ix_match_participant_user", table_name="match_participant", schema="gam")
    op.drop_table("match_participant", schema="gam")
    op.drop_index("ix_game_match_creator_day", table_name="game_match", schema="gam")
    op.drop_table("game_match", schema="gam")
