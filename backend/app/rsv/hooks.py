"""RSV 的事件订阅与对 SES 的注册：押金付清确认预约；到店后退还押金；桌况预留与登记关联
（S7a spec §4.2~§4.4）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.plt.service.events import Event, subscribe
from app.rsv.service import links, reservations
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


async def _mark(
    session: AsyncSession, rid: uuid.UUID, table_session_id: uuid.UUID, actor: Principal
) -> None:
    await links.mark_arrived(session, rid, table_session_id=table_session_id, actor=actor)


ses_service.register_reservation_links(held=_held, check=links.check_arrivable, mark=_mark)
