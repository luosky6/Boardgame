"""mbr_append_only：储值账本、权益核销、权益版本在数据库层禁止修改和删除（硬性规则 4）

积分账本只禁止修改：注销时按 privacy.md §3 删除该用户的积分明细，所以不拦 DELETE。
触发器函数复用 plt.forbid_modification()（0001 建立）。TRUNCATE 不受影响，测试清理用它。

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-14 10:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (表, 拦截的操作)
TABLES: tuple[tuple[str, str], ...] = (
    ("wallet_ledger", "UPDATE OR DELETE"),
    ("entitlement_redemption", "UPDATE OR DELETE"),
    ("benefit_version", "UPDATE OR DELETE"),
    ("points_ledger", "UPDATE"),
)


def upgrade() -> None:
    for table, ops in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE {ops} ON mbr.{table} "
            "FOR EACH ROW EXECUTE FUNCTION plt.forbid_modification()"
        )


def downgrade() -> None:
    for table, _ in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON mbr.{table}")
