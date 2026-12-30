"""rul_drop_chunks：删除旧的检索片段表和向量模型名（S29 T09）

以前切小节检索的规则库（format = CHUNK）不能再用：还在发布的改为退役，内容保留。

Revision ID: 0080
Revises: 0079
Create Date: 2026-12-30 19:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0080"
down_revision: str | None = "0079"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE rul.rule_kb SET status = 'RETIRED' WHERE format = 'CHUNK' AND status = 'PUBLISHED'"
    )
    op.alter_column("rule_kb", "format", server_default="WHOLE", schema="rul")
    op.drop_column("rule_kb", "embed_model", schema="rul")
    op.drop_table("rule_chunk", schema="rul")


def downgrade() -> None:
    """表和列恢复成空的：向量要重新建库才有；退役的旧格式规则库不会自动重新发布。"""
    op.create_table(
        "rule_chunk",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("ref_code", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("vec", postgresql.ARRAY(sa.REAL()), nullable=False),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_chunk_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_chunk")),
        schema="rul",
    )
    op.create_index("ix_rule_chunk_kb", "rule_chunk", ["kb_id"], unique=False, schema="rul")
    op.add_column(
        "rule_kb", sa.Column("embed_model", sa.String(length=64), nullable=True), schema="rul"
    )
    op.alter_column("rule_kb", "format", server_default="CHUNK", schema="rul")
