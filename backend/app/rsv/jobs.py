"""RSV 的定时任务：爽约、押金过期未付（S7a spec §4.4）；拼团截止未成团（S7b）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import scheduler
from app.rsv.service import parties
from app.rsv.service.reservations import sweep


@scheduler.job("rsv.sweep", every=timedelta(minutes=1))
async def rsv_sweep(session: AsyncSession) -> None:
    await sweep(session)


@scheduler.job("rsv.party.sweep", every=timedelta(minutes=1))
async def rsv_party_sweep(session: AsyncSession) -> None:
    await parties.sweep(session)
