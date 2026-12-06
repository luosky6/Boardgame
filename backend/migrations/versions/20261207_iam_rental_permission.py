"""iam_rental_permission：已有的预设"店员"角色加上权限点 gam.rental（S12b spec §6）

新库由种子按 permissions.md 的默认值创建角色，不需要这一步；这里只补已有的库。

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-07 03:20:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO iam.role_permission (role_id, permission_code)"
        " SELECT id, 'gam.rental' FROM iam.role WHERE code = 'staff' AND is_preset"
        " ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM iam.role_permission WHERE permission_code = 'gam.rental'")
