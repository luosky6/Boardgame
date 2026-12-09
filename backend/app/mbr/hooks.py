"""MBR 订阅的事件。

- S13b：用户注销 → 删除画像和自动化执行记录（privacy.md §3）。
- S18：订单付清、退款、绑定玩家、打分、注册 → 积分与徽章；注销 → 删除积分、兑换单、徽章。

导入本模块即完成注册（app.main 导入一次；测试在 tests/mbr 导入）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.mbr.service import automation, badges, points, segments
from app.plt.service.events import Event, subscribe


@subscribe("mbr.segments", "USER_DELETED")
async def user_deleted(session: AsyncSession, event: Event) -> None:
    uid = uuid.UUID(event.payload["user_id"])
    await segments.delete_user(session, uid)
    await automation.delete_user(session, uid)


@subscribe("mbr.points.delete", "USER_DELETED")
async def points_user_deleted(session: AsyncSession, event: Event) -> None:
    uid = uuid.UUID(event.payload["user_id"])
    await points.delete_user(session, uid)
    await badges.delete_user(session, uid)


@subscribe("mbr.points.spend", "ORDER_PAID")
async def on_order_paid(session: AsyncSession, event: Event) -> None:
    order_id = event.payload.get("order_id")
    if not order_id:
        return
    users = await points.earn_spend(session, uuid.UUID(order_id))
    await badges.check_quietly(session, users)


@subscribe("mbr.points.reverse", "REFUND_ISSUED")
async def on_refund(session: AsyncSession, event: Event) -> None:
    p = event.payload
    await points.reverse_spend(
        session, uuid.UUID(p["order_id"]), uuid.UUID(p["refund_id"]), int(p["amount_fen"])
    )


@subscribe("mbr.points.visit", "SEAT_BOUND")
async def on_seat_bound(session: AsyncSession, event: Event) -> None:
    uid = event.payload.get("user_id")
    if not uid or uid == "None":
        return
    await points.earn_visit(session, uuid.UUID(uid), event.occurred_at)
    await badges.check_quietly(session, [uuid.UUID(uid)])


@subscribe("mbr.points.rating", "TITLE_RATED")
async def on_title_rated(session: AsyncSession, event: Event) -> None:
    uid = uuid.UUID(event.payload["user_id"])
    await points.earn_rating(session, uid, uuid.UUID(event.payload["title_id"]), event.occurred_at)
    await badges.check_quietly(session, [uid])


@subscribe("mbr.points.referral", "USER_REGISTERED")
async def on_registered(session: AsyncSession, event: Event) -> None:
    ref = event.payload.get("referrer_id")
    if ref:
        await points.record_referral(session, uuid.UUID(event.payload["user_id"]), uuid.UUID(ref))
