"""配置版本（PLT-06 的基础）：读取某一时刻生效的配置。

- 门店自己的配置优先于全局默认（store_id 为空）。
- 只读取已发布（PUBLISHED）的版本；已发布的版本不能修改，只能新建版本。
- 同时保存（S28e）：请求里读到的配置版本放进响应头 X-Config-Base，保存时原样带回；
  publish 加锁后核对，版本变了就拒绝，不覆盖别人的改动。没带的照常保存。
"""

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Row, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import Conflict
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.models import ConfigVersion

PUBLISHED = "PUBLISHED"
BASE_HEADER = "X-Config-Base"


@dataclass
class _Versions:
    """一个请求里的配置版本：客户端带来的，和这次读到（或新发布）的。"""

    expected: dict[str, str] = field(default_factory=dict)
    seen: dict[str, str] = field(default_factory=dict)


_versions: ContextVar[_Versions | None] = ContextVar("config_versions", default=None)


def begin_request(header: str | None) -> Token[_Versions | None]:
    """中间件用：开始记录。请求头形如 "txn.settings=s3,dat.settings=g1"，看不懂的部分忽略。"""
    pairs = (p.split("=", 1) for p in (header or "").split(",") if "=" in p)
    return _versions.set(_Versions(expected={k.strip(): v.strip() for k, v in pairs}))


def end_request(token: Token[_Versions | None]) -> str:
    """中间件用：返回响应头的值，没读过配置时为空。"""
    v = _versions.get()
    _versions.reset(token)
    return ",".join(f"{k}={n}" for k, n in sorted(v.seen.items())) if v else ""


def _version(store_id: uuid.UUID | None, version_no: int) -> str:
    return f"{'g' if store_id is None else 's'}{version_no}"


async def get(
    session: AsyncSession,
    key: str,
    *,
    at: datetime | None = None,
    store_id: uuid.UUID | None = None,
) -> dict[str, Any] | None:
    at = clock.ensure_utc(at) if at else clock.now()
    store_id = store_id or current_store_id()
    row = await _effective(session, key, at, store_id)
    if (v := _versions.get()) is not None:
        v.seen[key] = _version(row.store_id, row.version_no) if row else "0"
    return row.value if row else None


async def _effective(
    session: AsyncSession, key: str, at: datetime, store_id: uuid.UUID
) -> Row[tuple[dict[str, Any], uuid.UUID | None, int]] | None:
    stmt = (
        select(ConfigVersion.value, ConfigVersion.store_id, ConfigVersion.version_no)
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
    return (await session.execute(stmt)).one_or_none()


async def publish(
    session: AsyncSession,
    key: str,
    value: dict[str, Any],
    *,
    effective_from: datetime,
    store_id: uuid.UUID | None = None,
) -> int:
    """新建并发布一个版本，返回版本号。store_id 为空表示全局默认。

    同一个键的发布排队进行（事务级锁）；请求带了读取时的版本而现在已经变了 → 409。
    """
    await session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"config:{key}", 0)))
    )
    versions = _versions.get()
    if versions is not None and (expected := versions.expected.get(key)) is not None:
        row = await _effective(session, key, clock.now(), store_id or current_store_id())
        if expected != (_version(row.store_id, row.version_no) if row else "0"):
            raise Conflict(
                "PLT_CONFIG_CHANGED", "这项设置刚被别人改过，请刷新页面，看过最新内容后再改"
            )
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
    if versions is not None:
        versions.seen[key] = _version(store_id, next_no)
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
