"""MBR 定时任务（S13b）：每个营业日刷新一次顾客画像，并触发自动化运营。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.mbr.service import segments
from app.plt.service import scheduler


@scheduler.job("mbr.segments", every=timedelta(hours=1))
async def mbr_segments(session: AsyncSession) -> None:
    await segments.refresh_if_due(session)
