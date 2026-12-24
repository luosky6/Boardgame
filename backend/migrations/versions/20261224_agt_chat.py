"""agt_chat：门店助手的对话编号和上一轮走的路径（S30，AGT-01）

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-24 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0072"
down_revision: str | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agt_message", sa.Column("chat_id", sa.String(length=64)), schema="agt")
    op.add_column("agt_message", sa.Column("route", sa.String(length=8)), schema="agt")
    op.add_column("agt_message", sa.Column("edition_id", sa.Uuid()), schema="agt")
    op.create_index(
        "ix_agt_message_chat", "agt_message", ["user_id", "chat_id", "created_at"], schema="agt"
    )
    op.drop_index("ix_agt_message_user", table_name="agt_message", schema="agt")
    op.create_index("ix_agt_cost_ledger_turn", "agt_cost_ledger", ["turn_id"], schema="agt")


def downgrade() -> None:
    op.drop_index("ix_agt_cost_ledger_turn", table_name="agt_cost_ledger", schema="agt")
    op.create_index("ix_agt_message_user", "agt_message", ["user_id", "created_at"], schema="agt")
    op.drop_index("ix_agt_message_chat", table_name="agt_message", schema="agt")
    op.drop_column("agt_message", "edition_id", schema="agt")
    op.drop_column("agt_message", "route", schema="agt")
    op.drop_column("agt_message", "chat_id", schema="agt")
