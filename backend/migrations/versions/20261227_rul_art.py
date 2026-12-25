"""rul_art：讲解的图片素材（S31 §4a，RUL-04）

只新增一张表，旧数据不变。降级会删掉已上传的素材。

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-26 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rule_art",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=12), nullable=False),
        sa.Column("mime", sa.String(length=32), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("mime IN ('image/png', 'image/webp')", name=op.f("ck_rule_art_mime")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_art")),
        sa.UniqueConstraint(
            "store_id", "edition_id", "name", name=op.f("uq_rule_art_store_id_edition_id_name")
        ),
        schema="rul",
    )


def downgrade() -> None:
    op.drop_table("rule_art", schema="rul")
