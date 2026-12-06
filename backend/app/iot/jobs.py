"""IOT 定时任务：推断时钟（MISSING、建议过期）、离线检查、观测清理（I0 spec §4、§5、§7）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.iot.service import health, ingest
from app.plt.service import scheduler


@scheduler.job("iot.inference.tick", every=timedelta(minutes=1))
async def iot_tick(session: AsyncSession) -> None:
    await ingest.tick(session)


@scheduler.job("iot.health.check", every=timedelta(minutes=1))
async def iot_health(session: AsyncSession) -> None:
    await health.check(session)


@scheduler.job("iot.observation.purge", every=timedelta(days=1))
async def iot_purge(session: AsyncSession) -> None:
    await ingest.purge(session)
