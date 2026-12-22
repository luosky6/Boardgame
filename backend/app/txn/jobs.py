"""TXN 的定时任务：关闭超时未付的线上支付（S28a）。"""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import scheduler
from app.txn.service import pay, refunds


@scheduler.job("txn.payment.sweep", every=timedelta(minutes=1))
async def payment_sweep(session: AsyncSession) -> None:
    await pay.sweep_overdue(session)


@scheduler.job("txn.refund.sweep", every=timedelta(minutes=1))
async def refund_sweep(session: AsyncSession) -> None:
    await refunds.sweep_pending(session)
