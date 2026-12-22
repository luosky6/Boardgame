"""AGT 的定时任务。"""

import asyncio
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.service import jobs, upkeep
from app.plt.service import scheduler


@scheduler.job("agt.sweep", every=timedelta(minutes=1))
async def agt_sweep(session: AsyncSession) -> None:
    await upkeep.sweep(session)


@scheduler.job("agt.purge", every=timedelta(hours=24))
async def agt_purge(session: AsyncSession) -> None:
    await upkeep.purge(session)


@scheduler.job("agt.jobs", every=timedelta(minutes=1))
async def agt_jobs(session: AsyncSession) -> None:
    """工作台后台任务（S27d）：心跳停了的重新排队；排队的补起（另起协程，下一轮也会补）。"""
    await jobs.sweep(session)
    asyncio.get_running_loop().create_task(jobs.kick())
