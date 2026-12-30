"""MBR 订阅的事件。

- S13b：用户注销 → 删除画像和自动化执行记录（privacy.md §3）。
- S39：储值有余额、会员卡没到期时不能注销。
- S18：订单付清、退款、绑定玩家、打分、注册 → 积分与徽章；注销 → 删除积分、兑换单、徽章。

导入本模块即完成注册（app.main 导入一次；测试在 tests/mbr 导入）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.reasons import Reason
from app.iam import service as iam
from app.mbr.service import automation, badges, memberships, points, segments, wallet
from app.plt.service.events import Event, subscribe


async def wallet_left(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if (await wallet.balance(session, user_id)).total_fen > 0:
        return Reason("你的储值还有余额，请先用完或到前台退款，再注销", "MBR_WALLET_LEFT")
    return None


async def card_valid(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await memberships.has_unexpired(session, user_id):
        return Reason("你的会员卡还没到期，请到前台退卡，或到期后再注销", "MBR_CARD_VALID")
    return None


iam.register_deletion_check(wallet_left)
iam.register_deletion_check(card_valid)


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
    amount = int(p["amount_fen"]) - int(p.get("overpaid_fen") or 0)  # 退多收的钱不收回积分（S51）
    if amount > 0:
        await points.reverse_spend(
            session, uuid.UUID(p["order_id"]), uuid.UUID(p["refund_id"]), amount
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
