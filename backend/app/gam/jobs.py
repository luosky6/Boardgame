"""GAM 的定时任务：想玩清单有货提醒（S10b）；租借到期、逾期、押金过期（S12b）；配件检查（S13c）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.gam.service import inspections, rentals, wishlist
from app.plt.service import scheduler


@scheduler.job("gam.wishlist.remind", every=timedelta(minutes=5))
async def gam_wishlist_remind(session: AsyncSession) -> None:
    await wishlist.remind(session)


@scheduler.job("gam.rental.sweep", every=timedelta(minutes=5))
async def gam_rental_sweep(session: AsyncSession) -> None:
    await rentals.sweep(session)


@scheduler.job("gam.inspection.sweep", every=timedelta(hours=1))
async def gam_inspection_sweep(session: AsyncSession) -> None:
    await inspections.sweep(session)
