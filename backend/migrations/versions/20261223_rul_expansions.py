"""rul_expansions：规则库包含的扩展、本店约定（S29，RUL-01、RUL-07）

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-23 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _list(name: str) -> sa.Column[list[object]]:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False)


def upgrade() -> None:
    op.add_column("rule_kb", _list("includes"), schema="rul")
    op.add_column("rule_section", sa.Column("ext", sa.String(length=32)), schema="rul")
    op.add_column("qa_message", _list("exts"), schema="rul")
    op.execute(
        "INSERT INTO plt.sys_dict_data"
        " (type_code, value, label, label_en, label_ja, sort, is_system)"
        " VALUES ('rul.patch_kind', 'HOUSE', '本店的约定', 'House rule', '当店の取り決め', 50, true)"
    )


def downgrade() -> None:
    # 旧代码把补丁卡当官方说明用，本店约定不能留给它
    op.execute("DELETE FROM rul.rule_patch WHERE kind = 'HOUSE'")
    op.execute(
        "DELETE FROM plt.sys_dict_data WHERE type_code = 'rul.patch_kind' AND value = 'HOUSE'"
    )
    op.drop_column("qa_message", "exts", schema="rul")
    op.drop_column("rule_section", "ext", schema="rul")
    op.drop_column("rule_kb", "includes", schema="rul")
