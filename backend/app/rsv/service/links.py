"""给 SES 用的预约查询与到店关联（S7a spec §4.2、§4.3）。RSV 不导入 SES。"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict
from app.core.store import current_store_id
from app.rsv.models import ACTIVE, ARRIVED, CONFIRMED, Reservation
from app.rsv.schemas import HeldReservation, ReservationOut
from app.rsv.service.reservations import _load, _publish, _set_status, get_settings, outs
from app.str import service as str_service


async def held_tables(
    session: AsyncSession, at: datetime | None = None
) -> dict[uuid.UUID, HeldReservation]:
    """预留生效窗口内（开始前 hold_before ~ 开始后 no_show）的预留，每张桌取最早的一条。"""
    s = await get_settings(session)
    now = at or clock.now()
    rows = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.held_table_id.is_not(None),
            Reservation.status.in_(ACTIVE),
            Reservation.start_at <= now + timedelta(minutes=s.hold_before_minutes),
            Reservation.start_at > now - timedelta(minutes=s.no_show_minutes),
        )
        .order_by(Reservation.start_at, Reservation.id)
    )
    out: dict[uuid.UUID, HeldReservation] = {}
    for r in rows:
        assert r.held_table_id is not None
        out.setdefault(
            r.held_table_id,
            HeldReservation(
                reservation_id=r.id,
                table_id=r.held_table_id,
                start_at=r.start_at,
                party_size=r.party_size,
            ),
        )
    return out


async def held_reservation(session: AsyncSession, table_id: uuid.UUID) -> HeldReservation | None:
    return (await held_tables(session)).get(table_id)


async def _today(session: AsyncSession) -> tuple[datetime, datetime]:
    day = await str_service.business_day(session)
    return await str_service.day_bounds(session, day)


async def arrivals(session: AsyncSession) -> list[ReservationOut]:
    """今天待到店（CONFIRMED）的预约，S-02 关联用。"""
    start, end = await _today(session)
    rows = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.status == CONFIRMED,
            Reservation.start_at >= start,
            Reservation.start_at < end,
        )
        .order_by(Reservation.start_at, Reservation.id)
    )
    return await outs(session, list(rows))


async def mark_arrived(
    session: AsyncSession,
    reservation_id: uuid.UUID,
    *,
    table_session_id: uuid.UUID,
    actor: Principal,
) -> None:
    """入桌登记关联预约：同一事务里 CONFIRMED → ARRIVED（S7a-AC-04、05）。"""
    r = await _load(session, reservation_id, lock=True)
    start, end = await _today(session)
    if r.status != CONFIRMED or not start <= r.start_at < end:
        raise Conflict("RSV_NOT_ARRIVABLE", "这条预约不能关联：不是今天待到店的预约")
    _set_status(r, ARRIVED)
    r.arrived_table_session_id = table_session_id
    await session.flush()
    await _publish(session, r, "RESERVATION_ARRIVED", actor, table_session_id=str(table_session_id))


async def check_arrivable(session: AsyncSession, reservation_id: uuid.UUID) -> None:
    """登记前预检，避免先锁桌后失败（失败时整个事务回滚，这里只为早点给出明确错误）。"""
    r = await _load(session, reservation_id)
    start, end = await _today(session)
    if r.status != CONFIRMED or not start <= r.start_at < end:
        raise Conflict("RSV_NOT_ARRIVABLE", "这条预约不能关联：不是今天待到店的预约")
