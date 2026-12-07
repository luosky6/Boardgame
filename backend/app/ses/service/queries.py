"""查询：可视化桌况（S-01）、C-05 桌位页、我的计时（C-06 / C-01），以及给其他模块的只读接口。

顾客接口只返回本人的玩家；C-05 的访客列表只有编号和开始时间（R31、S4 spec §4.9）。
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.ses.models import BILLING_STATUSES, OPEN, CheckoutSeat, Seat, TableSession
from app.ses.schemas import (
    BoardHeld,
    BoardOut,
    BoardSeat,
    BoardTable,
    MySeatOut,
    SessionOut,
    TableEntryOut,
    VisitorOut,
)
from app.ses.service import reservation_links
from app.ses.service.common import open_session_of_table, session_out
from app.str import service as str_service


async def board(session: AsyncSession) -> BoardOut:
    """全店桌况：每张桌 + OPEN 会话 + 计费中的玩家（一次返回，定时刷新用）。"""
    tables = await str_service.list_tables(session)
    sessions = {
        ts.table_id: ts
        for ts in (
            await session.execute(
                select(TableSession).where(
                    TableSession.store_id == current_store_id(), TableSession.status == OPEN
                )
            )
        ).scalars()
    }
    seats_by_session: dict[uuid.UUID, list[Seat]] = {}
    if sessions:
        rows = await session.execute(
            select(Seat)
            .where(
                Seat.table_session_id.in_([s.id for s in sessions.values()]),
                Seat.status.in_(BILLING_STATUSES),
            )
            .order_by(Seat.seq_no)
        )
        for seat in rows.scalars():
            seats_by_session.setdefault(seat.table_session_id, []).append(seat)
    quoted = [s.id for seats in seats_by_session.values() for s in seats if s.status != "ACTIVE"]
    checkout_of: dict[uuid.UUID, uuid.UUID] = {}
    if quoted:
        rows = await session.execute(
            select(CheckoutSeat.seat_id, CheckoutSeat.checkout_id).where(
                CheckoutSeat.seat_id.in_(quoted), CheckoutSeat.active
            )
        )
        checkout_of = {r[0]: r[1] for r in rows}
    nicknames: dict[uuid.UUID, str | None] = {}
    for seats in seats_by_session.values():
        for seat in seats:
            if seat.user_id is not None and seat.user_id not in nicknames:
                brief = await iam_service.get_user_brief(session, seat.user_id)
                nicknames[seat.user_id] = (brief.nickname or brief.code) if brief else None
    held = await reservation_links.held_tables(session)
    out = []
    for t in tables:
        ts = sessions.get(t.id)
        h = held.get(t.id) if ts is None else None
        seats = seats_by_session.get(ts.id, []) if ts else []
        out.append(
            BoardTable(
                table_id=t.id,
                code=t.code,
                short_code=t.short_code,
                name=t.name,
                zone=t.zone,
                capacity=t.capacity,
                table_type_id=t.table_type_id,
                service_status=t.service_status,
                version=t.version,
                session_id=ts.id if ts else None,
                locked_at=ts.locked_at if ts else None,
                seats=[
                    BoardSeat(
                        id=s.id,
                        label=s.label,
                        status=s.status,  # type: ignore[arg-type]
                        checkout_id=checkout_of.get(s.id),
                        note=s.note,
                        nickname=nicknames.get(s.user_id) if s.user_id else None,
                        bound=s.user_id is not None,
                        started_at=s.started_at,
                    )
                    for s in seats
                ],
                over_capacity=len(seats) > t.capacity,
                held=BoardHeld(
                    reservation_id=h.reservation_id, start_at=h.start_at, party_size=h.party_size
                )
                if h
                else None,
            )
        )
    return BoardOut(tables=out, server_time=clock.now())


async def _my_seat(session: AsyncSession, user_id: uuid.UUID) -> Seat | None:
    return (
        await session.execute(
            select(Seat).where(Seat.user_id == user_id, Seat.status.in_(BILLING_STATUSES))
        )
    ).scalar_one_or_none()


async def _my_seat_out(session: AsyncSession, seat: Seat) -> MySeatOut:
    ts = await session.get(TableSession, seat.table_session_id)
    assert ts is not None
    table = await str_service.get_table(session, ts.table_id)
    return MySeatOut(
        seat_id=seat.id,
        label=seat.label,
        table_id=table.id,
        table_code=table.code,
        started_at=seat.started_at,
        status=seat.status,  # type: ignore[arg-type]
        server_time=clock.now(),
    )


async def my_current(session: AsyncSession, *, principal: Principal) -> MySeatOut | None:
    """我绑定的计费中玩家（C-06、C-01）；没有返回 None。"""
    if principal.user_id is None:
        return None
    seat = await _my_seat(session, principal.user_id)
    return await _my_seat_out(session, seat) if seat else None


async def table_entry(
    session: AsyncSession, token: str, *, principal: Principal | None
) -> TableEntryOut:
    """C-05：扫桌位码打开的页面。未登录只有公开信息；登录后带我的玩家和本桌访客列表。"""
    public = await str_service.resolve_tag(session, token)
    ts = await open_session_of_table(session, public.id)
    logged_in = principal is not None and principal.user_id is not None
    my_seat: MySeatOut | None = None
    visitors: list[VisitorOut] = []
    if logged_in and ts is not None:
        assert principal is not None and principal.user_id is not None
        mine = await _my_seat(session, principal.user_id)
        if mine is not None and mine.table_session_id == ts.id:
            my_seat = await _my_seat_out(session, mine)
        rows = await session.execute(
            select(Seat)
            .where(
                Seat.table_session_id == ts.id,
                Seat.status.in_(BILLING_STATUSES),
                Seat.user_id.is_(None),
            )
            .order_by(Seat.seq_no)
        )
        visitors = [
            VisitorOut(seat_id=s.id, label=s.label, started_at=s.started_at) for s in rows.scalars()
        ]
    return TableEntryOut(
        table_id=public.id,
        table_code=public.code,
        table_name=public.name,
        table_type_name=public.table_type_name,
        capacity=public.capacity,
        service_status=public.service_status,
        occupied=ts is not None,
        logged_in=logged_in,
        my_seat=my_seat,
        visitors=visitors,
        server_time=clock.now(),
    )


# ---------- 给其他模块的只读接口（modules.md SES） ----------


async def get_open_session(session: AsyncSession, table_id: uuid.UUID) -> SessionOut | None:
    ts = await open_session_of_table(session, table_id)
    return await session_out(session, ts) if ts else None


async def lock_open_session(session: AsyncSession, table_id: uuid.UUID) -> uuid.UUID | None:
    """锁住某桌的 OPEN 会话（FOR UPDATE）并返回其 ID；与释放互斥（GAM 登记在桌用，S6 §4.1）。"""
    ts = await open_session_of_table(session, table_id, lock=True)
    return ts.id if ts else None


async def open_sessions(
    session: AsyncSession, table_ids: list[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """桌位 → 未关闭的桌位会话 ID（只读，不加锁；IOT 影子模式判断用，I0）。"""
    if not table_ids:
        return {}
    rows = await session.execute(
        select(TableSession.table_id, TableSession.id).where(
            TableSession.table_id.in_(table_ids), TableSession.status == OPEN
        )
    )
    return dict(rows.tuples().all())


async def get_active_seat(session: AsyncSession, user_id: uuid.UUID) -> MySeatOut | None:
    seat = await _my_seat(session, user_id)
    return await _my_seat_out(session, seat) if seat else None


async def is_user_at_table(session: AsyncSession, user_id: uuid.UUID, table_id: uuid.UUID) -> bool:
    row = await session.scalar(
        select(Seat.id)
        .join(TableSession, TableSession.id == Seat.table_session_id)
        .where(
            Seat.user_id == user_id,
            Seat.status.in_(BILLING_STATUSES),
            TableSession.table_id == table_id,
            TableSession.status == OPEN,
        )
    )
    return row is not None


async def list_active_seats(session: AsyncSession) -> list[MySeatOut]:
    rows = await session.execute(
        select(Seat)
        .where(Seat.store_id == current_store_id(), Seat.status.in_(BILLING_STATUSES))
        .order_by(Seat.started_at)
    )
    return [await _my_seat_out(session, s) for s in rows.scalars()]


@dataclass(frozen=True)
class BillingSession:
    table_session_id: uuid.UUID
    table_id: uuid.UUID
    seats: int  # 计费中（含结账中）的玩家数
    earliest_started_at: datetime


async def billing_sessions(session: AsyncSession) -> list[BillingSession]:
    """有计费中玩家的桌位会话（OPS 超时未结账异常用，S8a）。"""
    rows = await session.execute(
        select(
            TableSession.id,
            TableSession.table_id,
            func.count(Seat.id),
            func.min(Seat.started_at),
        )
        .join(Seat, Seat.table_session_id == TableSession.id)
        .where(
            TableSession.store_id == current_store_id(),
            TableSession.status == OPEN,
            Seat.status.in_(BILLING_STATUSES),
        )
        .group_by(TableSession.id, TableSession.table_id)
    )
    return [BillingSession(a, b, c, d) for a, b, c, d in rows.all()]


async def billing_count(session: AsyncSession, table_session_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(Seat)
            .where(Seat.table_session_id == table_session_id, Seat.status.in_(BILLING_STATUSES))
        )
        or 0
    )


async def people_at_tables(session: AsyncSession) -> dict[uuid.UUID, int]:
    """各桌在桌（计费中）的玩家人数（S14h，地图上的匿名小人）：只有数字，不含任何玩家信息。"""
    rows = await session.execute(
        select(TableSession.table_id, func.count(Seat.id))
        .join(Seat, Seat.table_session_id == TableSession.id)
        .where(
            TableSession.store_id == current_store_id(),
            TableSession.status == OPEN,
            Seat.status.in_(BILLING_STATUSES),
        )
        .group_by(TableSession.table_id)
    )
    return {table_id: n for table_id, n in rows.all()}


async def table_states(session: AsyncSession) -> dict[uuid.UUID, str]:
    """桌位的占用状态（给 GAM 在店状态用，不含人）：BUSY 有未关闭会话，HELD 预约预留中。

    没有出现在结果里的桌位是空闲的；停用由 STR 自己判断。
    """
    states: dict[uuid.UUID, str] = dict.fromkeys(
        await reservation_links.held_tables(session), "HELD"
    )
    rows = await session.execute(
        select(TableSession.table_id).where(
            TableSession.store_id == current_store_id(), TableSession.status == OPEN
        )
    )
    for (table_id,) in rows:
        states[table_id] = "BUSY"
    return states
