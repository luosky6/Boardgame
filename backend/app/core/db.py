"""数据库：引擎、模型基类、每个请求一个事务（工作单元）。

- 每个模块一个 PostgreSQL schema，模型在 __table_args__ 中声明自己的 schema。
- 路由通过 `DbSession` 依赖拿到会话：接口函数正常返回时提交，抛出异常时回滚；
  提交发生在响应发出之前（Depends scope="function"）。
- 需要在提交之后做的事（例如唤醒事件分发器）用 `on_commit()` 登记。
"""

import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import DateTime, MetaData, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        uuid.UUID: Uuid(),
        dict[str, Any]: JSONB(),
    }


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None

AfterCommit = Callable[[], Awaitable[None] | None]


def configure_engine(url: str | None = None, **kwargs: Any) -> AsyncEngine:
    """创建（或替换）全局引擎。测试中用它切换到测试库。"""
    global _engine, _sessionmaker
    url = url or get_settings().runtime_database_url
    # PostgreSQL 按连接时区返回 timestamptz。API 约定为 UTC，不能依赖宿主机时区。
    connect_args = dict(kwargs.pop("connect_args", {}))
    options = connect_args.get(
        "options", make_url(url).query.get("options", os.getenv("PGOPTIONS", ""))
    )
    connect_args["options"] = f"{options} -c timezone=UTC".strip()
    # 报错信息里不带 SQL 参数：里面有支付码、昵称等（S48）
    _engine = create_async_engine(
        url, pool_pre_ping=True, hide_parameters=True, connect_args=connect_args, **kwargs
    )
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    return _engine or configure_engine()


def sessionmaker() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is None:
        configure_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine, _sessionmaker = None, None


def on_commit(session: AsyncSession, callback: AfterCommit) -> None:
    """登记一个在事务成功提交之后执行的回调。"""
    session.info.setdefault("after_commit", []).append(callback)


async def run_after_commit(session: AsyncSession) -> None:
    """执行登记的回调。事务结束时自动调用；路由自己提交后要马上拿到结果时也可以直接调用。"""
    for callback in session.info.pop("after_commit", []):
        result = callback()
        if result is not None:
            await result


async def transaction() -> AsyncIterator[AsyncSession]:
    """一个事务：正常结束提交，异常回滚。路由和后台任务共用。"""
    async with sessionmaker()() as session:
        async with session.begin():
            yield session
        await run_after_commit(session)


class UnitOfWork:
    """在路由之外使用：`async with UnitOfWork() as session: ...`。"""

    async def __aenter__(self) -> AsyncSession:
        self.session = sessionmaker()()
        self._tx = await self.session.begin()
        return self.session

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if exc is None:
                await self._tx.commit()
            else:
                await self._tx.rollback()
        finally:
            await self.session.close()
        if exc is None:
            await run_after_commit(self.session)


DbSession = Annotated[AsyncSession, Depends(transaction, scope="function")]


async def check_runtime_role() -> None:
    """正式环境启动检查（安全审查 H2）：应用连库的账号必须是受限的运行时账号。

    不能是超级用户，也不能改审计日志（说明 grant-runtime 授过权、只追加的表收回了 UPDATE）。
    """
    async with get_engine().connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT r.rolsuper,"
                    " has_table_privilege(current_user, 'plt.audit_log', 'UPDATE')"
                    " FROM pg_roles r WHERE r.rolname = current_user"
                )
            )
        ).one()
    if row[0] or row[1]:
        raise RuntimeError(
            "生产环境的数据库账号权限过大：请设置 APP_DB_PASSWORD，"
            "并在迁移后执行 python -m app.dbtools grant-runtime"
        )
