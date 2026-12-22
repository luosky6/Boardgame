"""plt_llm_price：规则问答和门店助手的模型单价合并为一份（S28d，RUL-01、AGT-01）

取两处当前生效的值，每项取较大值（估算偏高，不会突破上限）。旧设置里的单价字段留在历史版本里，
读取时忽略。

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-22 23:58:00
"""

import json
import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEY = "plt.llm_price"
OLD_KEYS = ("rul.settings", "agt.settings")
DEFAULT = {"price_in": 2000, "price_cached": 40, "price_out": 8000}


def _effective(conn: sa.Connection, key: str, store_id: uuid.UUID | None) -> dict[str, Any]:
    """某门店当前生效的配置：门店自己的优先，其次全局默认（与 plt.service.config.get 一致）。"""
    value = conn.scalar(
        sa.text(
            "SELECT value FROM plt.config_version WHERE key = :key AND status = 'PUBLISHED' "
            "AND effective_from <= now() "
            "AND (store_id IS NULL OR store_id = CAST(:store AS uuid)) "
            "ORDER BY store_id IS NULL, effective_from DESC, version_no DESC LIMIT 1"
        ),
        {"key": key, "store": store_id},
    )
    return value or {}


def upgrade() -> None:
    conn = op.get_bind()
    stores = conn.scalars(
        sa.text(
            "SELECT DISTINCT store_id FROM plt.config_version WHERE key IN :keys "
            "ORDER BY store_id NULLS FIRST"
        ).bindparams(sa.bindparam("keys", OLD_KEYS, expanding=True))
    ).all()
    inherited = DEFAULT
    for store_id in stores:
        old = [_effective(conn, k, store_id) for k in OLD_KEYS]
        price = {f: max(o.get(f, d) for o in old) for f, d in DEFAULT.items()}
        if price == inherited:
            continue  # 与继承到的值相同，不用另存
        if store_id is None:
            inherited = price
        conn.execute(
            sa.text(
                "INSERT INTO plt.config_version "
                "(id, store_id, key, version_no, value, effective_from, status) VALUES "
                "(gen_random_uuid(), :store, :key, 1, CAST(:value AS jsonb), now(), 'PUBLISHED')"
            ),
            {"store": store_id, "key": KEY, "value": json.dumps(price)},
        )


def downgrade() -> None:
    # 旧版本从 rul.settings、agt.settings 读单价；合并后保存过的设置里没有单价，会按默认值估算
    op.execute(sa.text("DELETE FROM plt.config_version WHERE key = :key").bindparams(key=KEY))
