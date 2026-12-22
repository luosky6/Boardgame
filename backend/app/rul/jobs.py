"""RUL 的定时任务（plan §4）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import scheduler
from app.rul.service import ask, build


@scheduler.job("rul.sweep", every=timedelta(minutes=1))
async def rul_sweep(session: AsyncSession) -> None:
    await ask.sweep(session)


@scheduler.job("rul.purge", every=timedelta(hours=24))
async def rul_purge(session: AsyncSession) -> None:
    await ask.purge(session)
    await build.purge(session)
