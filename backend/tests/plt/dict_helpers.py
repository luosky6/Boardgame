"""字典表清理时保留（conftest.REFERENCE_TABLES）；会改字典的测试用这里的夹具按原样还原。"""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.plt.models import SysDictData
from app.plt.service import dicts
from tests.conftest import TEST_URL


@pytest.fixture
async def restore_dicts() -> AsyncIterator[None]:
    dicts.clear_cache()
    engine = create_async_engine(TEST_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(select(SysDictData.__table__))).mappings()]
    yield
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE plt.sys_dict_data"))
        await conn.execute(SysDictData.__table__.insert(), rows)
    await engine.dispose()
    dicts.clear_cache()
