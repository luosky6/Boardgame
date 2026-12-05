"""IAM 的定时任务：清理过期的身份码和后台登录票据。"""

from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.iam.models import AdminLoginTicket
from app.iam.service import purge_expired_codes
from app.plt.service import scheduler


@scheduler.job("iam.purge_expired", every=timedelta(hours=1))
async def purge_expired(session: AsyncSession) -> None:
    await purge_expired_codes(session)
    await session.execute(
        delete(AdminLoginTicket).where(
            AdminLoginTicket.expires_at <= clock.now() - timedelta(days=1)
        )
    )
