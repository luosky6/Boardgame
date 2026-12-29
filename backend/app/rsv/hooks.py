"""RSV 的事件订阅与对 SES 的注册：押金付清确认预约；到店后退还押金；桌况预留与登记关联
（S7a spec §4.2~§4.4）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.reasons import Reason
from app.iam import service as iam
from app.plt.service import notify
from app.plt.service.events import Event, subscribe
from app.rsv.service import links, parties, reservations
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


async def upcoming(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await reservations.has_active(session, user_id):
        return Reason("你还有没到店的预约，请先取消预约再注销", "RSV_UPCOMING")
    return None


async def in_party(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await parties.has_active(session, user_id):
        return Reason("你还在拼团里，请先退出或取消拼团再注销", "RSV_PARTY_ACTIVE")
    return None


iam.register_deletion_check(upcoming)
iam.register_deletion_check(in_party)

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
