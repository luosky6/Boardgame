"""MBR 定时任务。

- S13b：每个营业日刷新一次顾客画像，并触发自动化运营。
- S18：到期积分写过期行；超时未核销的商品兑换单作废并退回积分。
"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.mbr.service import points, segments
from app.plt.service import scheduler


@scheduler.job("mbr.segments", every=timedelta(hours=1))
async def mbr_segments(session: AsyncSession) -> None:
    await segments.refresh_if_due(session)


@scheduler.job("mbr.points.expire", every=timedelta(hours=1))
async def mbr_points_expire(session: AsyncSession) -> None:
    await points.expire_due(session)
