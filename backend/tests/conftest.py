"""测试基础设施：使用真实的 PostgreSQL 测试库（TEST_DATABASE_URL）。

- 测试会话开始时，把测试库清空并迁移到最新版本。
- 迁移后建立受限的运行时账号并授权（与正式环境一致，安全审查 H2），业务代码都用它连库；
  只有清理数据（TRUNCATE）用拥有者账号。
- 每个测试结束后清空所有业务数据（保留表结构）。
"""

import argparse
import asyncio
import functools
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import clock, db
from app.core.config import get_settings, runtime_url
from app.dbtools import grant_runtime
from app.dbtools import reset as reset_schemas
from app.plt.service.llm_price import LlmPrice
from app.registry import metadata

TEST_URL = get_settings().test_database_url
# 测试库的运行时账号：和开发库的 boardgame_app 分开，互不改对方的密码
TEST_RUNTIME_USER = "boardgame_app_test"
TEST_RUNTIME_PASSWORD = "test-only-runtime-password"  # noqa: S105
TEST_RUNTIME_URL = runtime_url(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)

# 由迁移写入的资料表（ADR 0015）：清理时保留；会改它们的测试用 tests/iam 的 catalog 夹具还原
REFERENCE_TABLES = {
    "iam.permission",
    "iam.menu",
    "iam.menu_permission",
    "plt.sys_dict_type",  # S28c；会改字典的测试用 tests/plt/dict_helpers 的 restore_dicts 还原
    "plt.sys_dict_data",
}


def alembic_config(url: str = TEST_URL) -> Config:
    cfg = Config("alembic.ini")
    cfg.cmd_opts = argparse.Namespace(x=[f"url={url}"])
    cfg.attributes["configure_logger"] = False
    return cfg


@functools.cache
def _owner_engine() -> AsyncEngine:
    return create_async_engine(TEST_URL, poolclass=NullPool)


@pytest.fixture(scope="session", autouse=True)
async def migrated_database() -> AsyncIterator[None]:
    await reset_schemas(TEST_URL)
    # Alembic 的 env.py 内部会调用 asyncio.run()，放到独立线程执行
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    db.configure_engine(TEST_RUNTIME_URL)
    yield
    await db.dispose_engine()
    await _owner_engine().dispose()


@pytest.fixture(autouse=True)
def peak_price(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """费用不随测试在几点跑而变：一律按高峰价。测时段的用例加 real_peak 标记。"""
    if request.node.get_closest_marker("real_peak") is None:
        monkeypatch.setattr(LlmPrice, "peak", lambda self, at, ahead=False: True)


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    yield
    clock.reset_clock()
    tables = ", ".join(
        f'"{t.schema}"."{t.name}"'
        for t in metadata.sorted_tables
        if t.fullname not in REFERENCE_TABLES
    )
    async with _owner_engine().begin() as conn:
        # 只追加的触发器只拦截 UPDATE / DELETE，TRUNCATE 用于测试清理
        # （运行时账号没有 TRUNCATE 权限，所以用拥有者账号）
        await conn.execute(text(f"TRUNCATE {tables}"))
