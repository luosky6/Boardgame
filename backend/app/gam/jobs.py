"""GAM 的定时任务：想玩清单有货提醒（S10b，GAM-12）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.gam.service import wishlist
from app.plt.service import scheduler


@scheduler.job("gam.wishlist.remind", every=timedelta(minutes=5))
async def gam_wishlist_remind(session: AsyncSession) -> None:
    await wishlist.remind(session)
