"""SES 注册到其他模块的检查钩子（依赖方向 SES → STR / IAM，反向调用靠注册）。

导入本模块即完成注册（app.main 导入一次；测试在 tests/ses/helpers 导入）。
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.iam import service as iam_service
from app.ses.models import BILLING_STATUSES, OPEN, Seat, TableSession
from app.str import service as str_service


async def table_in_use(session: AsyncSession, table_id: uuid.UUID) -> str | None:
    """有未结束的桌位会话时不能停用桌位。"""
    row = await session.scalar(
        select(TableSession.id).where(
            TableSession.table_id == table_id, TableSession.status == OPEN
        )
    )
    return "这张桌还有人在玩，结账或移走所有玩家后才能停用" if row else None


async def user_playing(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """绑定了计费中玩家的用户不能注销账号。"""
    row = await session.scalar(
        select(Seat.id).where(Seat.user_id == user_id, Seat.status.in_(BILLING_STATUSES))
    )
    return "你正在计时中，请先到前台结账再注销" if row else None


str_service.register_maintenance_check(table_in_use)
iam_service.register_deletion_check(user_playing)
