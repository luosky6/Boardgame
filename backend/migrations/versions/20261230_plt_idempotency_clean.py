"""plt_idempotency_clean：幂等记录加"个人资料已清掉的时间"和两个索引（S49，IAM-07）

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-30 12:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "idempotency_record",
        sa.Column("cleaned_at", sa.DateTime(timezone=True), nullable=True),
        schema="plt",
    )
    op.create_index(
        "ix_idempotency_record_uncleaned",
        "idempotency_record",
        ["created_at"],
        schema="plt",
        postgresql_where=sa.text("cleaned_at IS NULL"),
    )
    op.create_index(
        "ix_idempotency_record_actor",
        "idempotency_record",
        [sa.text('"right"(scope, 37)')],
        schema="plt",
    )


def downgrade() -> None:
    op.drop_index("ix_idempotency_record_actor", "idempotency_record", schema="plt")
    op.drop_index("ix_idempotency_record_uncleaned", "idempotency_record", schema="plt")
    op.drop_column("idempotency_record", "cleaned_at", schema="plt")
