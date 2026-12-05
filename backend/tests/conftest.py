"""测试基础设施：使用真实的 PostgreSQL 测试库（TEST_DATABASE_URL）。

- 测试会话开始时，把测试库清空并迁移到最新版本。
- 每个测试结束后清空所有业务数据（保留表结构）。
"""

import argparse
import asyncio
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core import clock, db
from app.core.config import get_settings
from app.dbtools import reset as reset_schemas
from app.registry import metadata

TEST_URL = get_settings().test_database_url


def alembic_config(url: str = TEST_URL) -> Config:
    cfg = Config("alembic.ini")
    cfg.cmd_opts = argparse.Namespace(x=[f"url={url}"])
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session", autouse=True)
async def migrated_database() -> AsyncIterator[None]:
    await reset_schemas(TEST_URL)
    # Alembic 的 env.py 内部会调用 asyncio.run()，放到独立线程执行
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
    db.configure_engine(TEST_URL)
    yield
    await db.dispose_engine()


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    yield
    clock.reset_clock()
    tables = ", ".join(f'"{t.schema}"."{t.name}"' for t in metadata.sorted_tables)
    async with db.get_engine().begin() as conn:
        # 审计日志的只追加触发器只拦截 UPDATE / DELETE，TRUNCATE 用于测试清理
        await conn.execute(text(f"TRUNCATE {tables}"))
