"""DAT 的定时任务：埋点按营业日汇总、过期原始记录清理（S9a spec §5.2）；天气补抓（S13d）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.dat.service.external import fetch_missing
from app.dat.service.personal import generate_due
from app.dat.service.quality import scan
from app.dat.service.tracking import purge, rollup
from app.plt.service import scheduler


@scheduler.job("dat.analytics.rollup", every=timedelta(hours=1))
async def dat_rollup(session: AsyncSession) -> None:
    await rollup(session)


@scheduler.job("dat.analytics.purge", every=timedelta(days=1))
async def dat_purge(session: AsyncSession) -> None:
    await purge(session)


@scheduler.job("dat.reports.generate", every=timedelta(hours=1))
async def dat_reports(session: AsyncSession) -> None:
    await generate_due(session)


@scheduler.job("dat.quality.scan", every=timedelta(hours=1))
async def dat_quality(session: AsyncSession) -> None:
    await scan(session)


@scheduler.job("dat.weather.fetch", every=timedelta(hours=1))
async def dat_weather(session: AsyncSession) -> None:
    await fetch_missing(session)
