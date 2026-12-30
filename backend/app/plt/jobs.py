"""PLT 的定时任务：清掉幂等记录里的顾客资料（S49）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import idempotency, scheduler


@scheduler.job("plt.idempotency_clean", every=timedelta(minutes=10))
async def clean_idempotency(session: AsyncSession) -> None:
    await idempotency.clean_personal(session)
