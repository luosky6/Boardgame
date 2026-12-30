"""S50-AC-07：应用连接始终按 UTC 读取 timestamptz，不依赖 PostgreSQL 默认时区。"""

import pytest
from sqlalchemy import text

from app.core import db
from tests.conftest import TEST_RUNTIME_URL


@pytest.mark.parametrize("timezone", ["UTC", "Australia/Sydney"])
async def test_connection_timezone(monkeypatch: pytest.MonkeyPatch, timezone: str):
    monkeypatch.setenv("PGOPTIONS", f"-c timezone={timezone} -c statement_timeout=23s")
    # 连接参数在创建引擎时读取，单独装配，结束后恢复原来的引擎与会话工厂。
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "_sessionmaker", None)
    engine = db.configure_engine(TEST_RUNTIME_URL)
    try:
        async with engine.connect() as conn:
            assert await conn.scalar(text("SHOW statement_timeout")) == "23s"
            stamp = await conn.scalar(text("SELECT TIMESTAMPTZ '2026-12-05 10:00:00+00'"))
            assert stamp.isoformat() == "2026-12-05T10:00:00+00:00"
    finally:
        await engine.dispose()
