"""SES 注册到其他模块的检查钩子（依赖方向 SES → STR / IAM，反向调用靠注册）。

导入本模块即完成注册（app.main 导入一次；测试在 tests/ses/helpers 导入）。
"""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict
from app.core.reasons import Reason
from app.iam import service as iam_service
from app.plt.service.events import Event, subscribe
from app.ses.models import BILLING_STATUSES, OPEN, Seat, SeatEvent, TableSession
from app.ses.service.checkout import complete_paid
from app.ses.service.common import register_bind_check
from app.str import service as str_service
from app.txn import service as txn_service


async def table_in_use(session: AsyncSession, table_id: uuid.UUID) -> str | None:
    """有未结束的桌位会话时不能停用桌位。"""
    row = await session.scalar(
        select(TableSession.id).where(
            TableSession.table_id == table_id, TableSession.status == OPEN
        )
    )
    return "这张桌还有人在玩，结账或移走所有玩家后才能停用" if row else None


async def table_type_in_use(
    session: AsyncSession, table_id: uuid.UUID | None, type_id: uuid.UUID
) -> None:
    """还有没结账的玩家在这桌坐过（包括已经换走的）时不能改桌型：他在这桌的时间按桌型算钱（S44）。"""
    if table_id is None:
        return
    seen = select(SeatEvent.seat_id).join(
        TableSession, TableSession.id == SeatEvent.table_session_id
    )
    row = await session.scalar(
        select(Seat.id)
        .join(TableSession, TableSession.id == Seat.table_session_id)
        .where(
            Seat.status.in_(BILLING_STATUSES),
            or_(
                TableSession.table_id == table_id,
                Seat.id.in_(seen.where(TableSession.table_id == table_id)),
            ),
        )
        .limit(1)
    )
    if row:
        raise Conflict(
            "STR_TABLE_TYPE_IN_USE",
            "这张桌还有没结账的玩家（包括从这桌换走的），全部结账后才能改桌型",
        )


async def user_playing(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """绑定了计费中玩家的用户不能注销账号。"""
    row = await session.scalar(
        select(Seat.id).where(Seat.user_id == user_id, Seat.status.in_(BILLING_STATUSES))
    )
    return Reason("你正在计时中，请先到前台结账再注销", "SES_PLAYING") if row else None


str_service.register_maintenance_check(table_in_use)
str_service.register_type_check(table_type_in_use)
iam_service.register_deletion_check(user_playing)


async def no_outstanding_debt(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """有欠款的用户不能被绑定到玩家（R18，billing-rules §6）。"""
    if await txn_service.has_outstanding_debt(session, user_id):
        return "该顾客有未补缴的欠款，请先补缴再入桌"
    return None


register_bind_check(no_outstanding_debt)


@subscribe("ses.checkout", "ORDER_PAID")
async def on_order_paid(session: AsyncSession, event: Event) -> None:
    """结账订单付清 → 关闭结账单里的玩家（S5a §4.3）。"""
    if event.payload.get("source_type") != "CHECKOUT":
        return
    await complete_paid(
        session, uuid.UUID(event.payload["source_id"]), uuid.UUID(event.payload["order_id"])
    )
