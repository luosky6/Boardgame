"""S1-AC-11：种子数据可以重复导入，不报错、不产生重复数据。"""

from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.plt.models import ConfigVersion
from app.plt.service import config
from seeds import run_all


async def test_seed_is_idempotent():
    async with UnitOfWork() as session:
        first = await run_all(session)
    async with UnitOfWork() as session:
        second = await run_all(session)
    assert first and second == []
    async with UnitOfWork() as session:
        count = (
            await session.execute(select(func.count()).select_from(ConfigVersion))
        ).scalar_one()
        tz = await config.get(session, "system.timezone")
    assert count == len(first)
    assert tz == {"business_timezone": "Asia/Shanghai"}
