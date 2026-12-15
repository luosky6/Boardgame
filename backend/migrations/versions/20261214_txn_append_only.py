"""txn_append_only：订单行、支付分摊在数据库层禁止修改和删除（硬性规则 4）

改价、优惠、冲正都追加负数行，不改原行。触发器函数复用 plt.forbid_modification()（0001 建立）。

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-14 10:05:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = ("order_line", "payment_allocation")


def upgrade() -> None:
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON txn.{table} "
            "FOR EACH ROW EXECUTE FUNCTION plt.forbid_modification()"
        )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON txn.{table}")
