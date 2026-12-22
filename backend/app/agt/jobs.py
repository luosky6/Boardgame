"""AGT 的定时任务。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.service import upkeep
from app.plt.service import scheduler


@scheduler.job("agt.sweep", every=timedelta(minutes=1))
async def agt_sweep(session: AsyncSession) -> None:
    await upkeep.sweep(session)


@scheduler.job("agt.purge", every=timedelta(hours=24))
async def agt_purge(session: AsyncSession) -> None:
    await upkeep.purge(session)
