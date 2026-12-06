"""RSV 的事件订阅与对 SES 的注册：押金付清确认预约；到店后退还押金；桌况预留与登记关联
（S7a spec §4.2~§4.4）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.plt.service import notify
from app.plt.service.events import Event, subscribe
from app.rsv.service import links, parties, reservations, waitlist
from app.ses import service as ses_service

DEPOSIT_SOURCE = "RSV_DEPOSIT"


@subscribe("rsv.deposit", "ORDER_PAID")
async def on_order_paid(session: AsyncSession, event: Event) -> None:
    if event.payload.get("source_type") != DEPOSIT_SOURCE:
        return
    await reservations.on_deposit_paid(session, uuid.UUID(event.payload["source_id"]))


@subscribe("rsv.arrived", "RESERVATION_ARRIVED")
async def on_arrived(session: AsyncSession, event: Event) -> None:
    await reservations.on_arrived(session, uuid.UUID(event.payload["reservation_id"]))


async def _held(session: AsyncSession) -> dict[uuid.UUID, ses_service.HeldInfo]:
    return {
        tid: ses_service.HeldInfo(
            reservation_id=h.reservation_id, start_at=h.start_at, party_size=h.party_size
        )
        for tid, h in (await links.held_tables(session)).items()
    }


async def _check(session: AsyncSession, kind: str, ref_id: uuid.UUID) -> None:
    if kind == ses_service.PARTY:
        await parties.check_arrivable(session, ref_id)
    else:
        await links.check_arrivable(session, ref_id)


async def _mark(
    session: AsyncSession,
    kind: str,
    ref_id: uuid.UUID,
    table_session_id: uuid.UUID,
    actor: Principal,
) -> None:
    if kind == ses_service.PARTY:
        await parties.mark_arrived(session, ref_id, table_session_id=table_session_id, actor=actor)
    else:
        await links.mark_arrived(session, ref_id, table_session_id=table_session_id, actor=actor)


ses_service.register_reservation_links(held=_held, check=_check, mark=_mark)


# ---------- 拼团提醒（S7b spec §4.5） ----------


@subscribe("rsv.party.confirmed", "PARTY_CONFIRMED")
async def on_party_confirmed(session: AsyncSession, event: Event) -> None:
    pid = uuid.UUID(event.payload["party_id"])
    notify.send(
        await parties.member_ids(session, pid),
        "PARTY_CONFIRMED",
        {"party_id": str(pid), "start_at": event.payload["start_at"]},
    )


@subscribe("rsv.party.cancelled", "PARTY_CANCELLED")
async def on_party_cancelled(session: AsyncSession, event: Event) -> None:
    pid = uuid.UUID(event.payload["party_id"])
    actor = event.payload.get("actor_user_id")
    ids = [u for u in await parties.member_ids(session, pid) if str(u) != actor]
    notify.send(
        ids, "PARTY_CANCELLED", {"party_id": str(pid), "start_at": event.payload["start_at"]}
    )


# ---------- 等位（S12a spec §4.4） ----------

WAITLIST_RESULT = {
    "TIMEOUT": "叫号超时已过号",
    "SKIPPED": "已过号",
    "DAY_END": "已过号",
    "STAFF": "已被店员取消",
}


@subscribe("rsv.waitlist.notify", "WAITLIST_CALLED", "WAITLIST_EXPIRED", "WAITLIST_CANCELLED")
async def on_waitlist(session: AsyncSession, event: Event) -> None:
    """叫号通知顾客本人；过号、店员取消告诉顾客结果。代客取号的号没有通知对象。"""
    p = event.payload
    if not p.get("user_id"):
        return
    uid = uuid.UUID(p["user_id"])
    if event.event_type == "WAITLIST_CALLED":
        notify.send(
            [uid],
            "WAITLIST_CALLED",
            {"ticket_id": p["ticket_id"], "number": p["number"], "deadline": p["call_deadline_at"]},
        )
        return
    reason = str(p.get("reason"))
    if reason not in WAITLIST_RESULT:
        return  # 顾客自己取消、注销不通知
    notify.send(
        [uid],
        "WAITLIST_ENDED",
        {"ticket_id": p["ticket_id"], "number": p["number"], "result": WAITLIST_RESULT[reason]},
    )


@subscribe("rsv.waitlist.table_free", "TABLE_RELEASED")
async def on_table_released(session: AsyncSession, event: Event) -> None:
    """桌位释放时还有人在等 → 提醒全体店员（不发群机器人）。"""
    n = await waitlist.waiting_count(session)
    if n > 0:
        await notify.notify_staff(
            session, "WAITLIST_TABLE_FREE", f"有空桌：等位 {n} 组", {"waiting": n}
        )


@subscribe("rsv.waitlist.user_deleted", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    await waitlist.on_user_deleted(session, uuid.UUID(event.payload["user_id"]))
