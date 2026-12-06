"""iam_iot_permission：已有的预设"店员"角色加上权限点 iot.view（IoT I0 spec §9）

新库由种子按 permissions.md 的默认值创建角色，不需要这一步；这里只补已有的库。

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-07 08:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO iam.role_permission (role_id, permission_code)"
        " SELECT id, 'iot.view' FROM iam.role WHERE code = 'staff' AND is_preset"
        " ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM iam.role_permission WHERE permission_code IN ('iot.view', 'iot.manage')"
    )
