"""OPS 的定时任务：打烊后仍有计费中玩家 → 超时未结账异常（S8a spec §4）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.ops.service.exceptions import check_overtime
from app.plt.service import scheduler


@scheduler.job("ops.overtime", every=timedelta(minutes=1))
async def ops_overtime(session: AsyncSession) -> None:
    await check_overtime(session)
