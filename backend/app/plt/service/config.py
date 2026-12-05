"""配置版本（PLT-06 的基础）：读取某一时刻生效的配置。

- 门店自己的配置优先于全局默认（store_id 为空）。
- 只读取已发布（PUBLISHED）的版本；已发布的版本不能修改，只能新建版本。
- 配置界面在 S10 实现，S1 只提供读取和种子写入。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.models import ConfigVersion

PUBLISHED = "PUBLISHED"


async def get(
    session: AsyncSession,
    key: str,
    *,
    at: datetime | None = None,
    store_id: uuid.UUID | None = None,
) -> dict[str, Any] | None:
    at = clock.ensure_utc(at) if at else clock.now()
    store_id = store_id or current_store_id()
    stmt = (
        select(ConfigVersion.value)
        .where(
            ConfigVersion.key == key,
            ConfigVersion.status == PUBLISHED,
            ConfigVersion.effective_from <= at,
            or_(ConfigVersion.store_id == store_id, ConfigVersion.store_id.is_(None)),
        )
        # 门店配置优先，其次按生效时间和版本号取最新
        .order_by(
            ConfigVersion.store_id.is_(None),
            ConfigVersion.effective_from.desc(),
            ConfigVersion.version_no.desc(),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def publish(
    session: AsyncSession,
    key: str,
    value: dict[str, Any],
    *,
    effective_from: datetime,
    store_id: uuid.UUID | None = None,
) -> int:
    """新建并发布一个版本，返回版本号。store_id 为空表示全局默认。"""
    next_no = (
        await session.execute(
            select(func.coalesce(func.max(ConfigVersion.version_no), 0) + 1).where(
                ConfigVersion.key == key,
                ConfigVersion.store_id.is_(None)
                if store_id is None
                else ConfigVersion.store_id == store_id,
            )
        )
    ).scalar_one()
    session.add(
        ConfigVersion(
            id=new_id(),
            store_id=store_id,
            key=key,
            version_no=next_no,
            value=value,
            effective_from=clock.ensure_utc(effective_from),
            status=PUBLISHED,
        )
    )
    await session.flush()
    return next_no


async def ensure_default(
    session: AsyncSession,
    key: str,
    value: dict[str, Any],
    *,
    effective_from: datetime,
) -> bool:
    """种子数据用：全局默认还没有任何版本时才发布第一版。返回是否新建。可以重复执行。"""
    exists = (
        await session.execute(
            select(ConfigVersion.id)
            .where(ConfigVersion.key == key, ConfigVersion.store_id.is_(None))
            .limit(1)
        )
    ).scalar_one_or_none()
    if exists is not None:
        return False
    await publish(session, key, value, effective_from=effective_from)
    return True
