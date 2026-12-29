"""SES 给 DAT 的只读统计接口（S9a spec §6）：只查本模块的表，不含个人资料。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.ses.models import (
    BILLING_STATUSES,
    EV_BOUND,
    EV_START_CORRECTED,
    REMOVED,
    Seat,
    SeatEvent,
    TableSession,
)


@dataclass(frozen=True)
class SeatStat:
    id: uuid.UUID
    table_session_id: uuid.UUID
    business_day: date
    started_at: datetime
    end_at: datetime | None  # 计费截止；还在计时为空
    status: str
    user_ids: frozenset[uuid.UUID]  # 绑定过的用户（解绑后仍在）
    corrected: bool  # 修正过开始时间


@dataclass(frozen=True)
class SessionStat:
    id: uuid.UUID
    table_id: uuid.UUID
    locked_at: datetime
    released_at: datetime | None


async def _bound_users(
    session: AsyncSession, seat_ids: list[uuid.UUID]
) -> dict[uuid.UUID, set[uuid.UUID]]:
    out: dict[uuid.UUID, set[uuid.UUID]] = {}
    rows = await session.execute(
        select(SeatEvent.seat_id, SeatEvent.payload["user_id"].astext).where(
            SeatEvent.seat_id.in_(seat_ids), SeatEvent.type == EV_BOUND
        )
    )
    for sid, uid in rows.all():
        if uid and uid != "None":
            out.setdefault(sid, set()).add(uuid.UUID(uid))
    return out


async def stat_seats(
    session: AsyncSession,
    first: date,
    last: date,
    window: tuple[datetime, datetime] | None = None,
) -> list[SeatStat]:
    """营业日在 [first, last] 内、没有被移除的玩家；给了 window 时再加上计时时段与它相交的
    （例如前一个营业日开始、一直计时到今天的），调用方按 business_day 区分人次。"""
    cond = Seat.business_day.between(first, last)
    if window:
        end = func.coalesce(Seat.billing_end_at, Seat.closed_at)
        cond = or_(
            cond,
            and_(Seat.started_at < window[1], or_(end.is_(None), end > window[0])),
        )
    seats = list(
        await session.scalars(
            select(Seat).where(Seat.store_id == current_store_id(), cond, Seat.status != REMOVED)
        )
    )
    ids = [s.id for s in seats]
    bound = await _bound_users(session, ids) if ids else {}
    corrected = (
        set(
            await session.scalars(
                select(SeatEvent.seat_id)
                .where(SeatEvent.seat_id.in_(ids), SeatEvent.type == EV_START_CORRECTED)
                .distinct()
            )
        )
        if ids
        else set()
    )
    out = []
    for s in seats:
        users = set(bound.get(s.id, set()))
        if s.user_id:
            users.add(s.user_id)
        out.append(
            SeatStat(
                id=s.id,
                table_session_id=s.table_session_id,
                business_day=s.business_day,
                started_at=s.started_at,
                end_at=s.billing_end_at or s.closed_at,
                status=s.status,
                user_ids=frozenset(users),
                corrected=s.id in corrected,
            )
        )
    return out


async def stat_table_sessions(
    session: AsyncSession, t0: datetime, t1: datetime
) -> list[SessionStat]:
    """与时间窗 [t0, t1) 相交的桌位会话。"""
    rows = await session.execute(
        select(
            TableSession.id, TableSession.table_id, TableSession.locked_at, TableSession.released_at
        ).where(
            TableSession.store_id == current_store_id(),
            TableSession.locked_at < t1,
            or_(TableSession.released_at.is_(None), TableSession.released_at > t0),
        )
    )
    return [SessionStat(*r) for r in rows.all()]


async def first_bound_days(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, date]:
    """每个用户第一次绑定玩家的营业日（新客判断用；被移除的玩家不算）。"""
    if not user_ids:
        return {}
    keys = [str(u) for u in user_ids]
    uid = SeatEvent.payload["user_id"].astext.label("uid")
    via_event = await session.execute(
        select(uid, func.min(Seat.business_day))
        .join(Seat, Seat.id == SeatEvent.seat_id)
        .where(
            SeatEvent.type == EV_BOUND,
            uid.in_(keys),
            Seat.status != REMOVED,
        )
        .group_by("uid")
    )
    out: dict[uuid.UUID, date] = {uuid.UUID(u): d for u, d in via_event.all()}
    direct = await session.execute(
        select(Seat.user_id, func.min(Seat.business_day))
        .where(Seat.user_id.in_(user_ids), Seat.status != REMOVED)
        .group_by(Seat.user_id)
    )
    for uid, d in direct.all():
        if uid and (uid not in out or d < out[uid]):
            out[uid] = d
    return out


# ---------- 个人数据（S9b） ----------


@dataclass(frozen=True)
class Binding:
    seat_id: uuid.UUID
    table_session_id: uuid.UUID
    user_id: uuid.UUID
    business_day: date
    started_at: datetime
    end_at: datetime | None


def _binding(s: Seat) -> Binding:
    assert s.user_id is not None
    return Binding(
        s.id,
        s.table_session_id,
        s.user_id,
        s.business_day,
        s.started_at,
        s.billing_end_at or s.closed_at,
    )


async def user_seats(
    session: AsyncSession, user_id: uuid.UUID, first: date | None = None, last: date | None = None
) -> list[Binding]:
    """本人当前绑定、未被移除的玩家（个人数据只认当前绑定）。"""
    stmt = select(Seat).where(
        Seat.store_id == current_store_id(), Seat.user_id == user_id, Seat.status != REMOVED
    )
    if first:
        stmt = stmt.where(Seat.business_day >= first)
    if last:
        stmt = stmt.where(Seat.business_day <= last)
    return [_binding(s) for s in await session.scalars(stmt.order_by(Seat.started_at))]


async def seat_sessions(
    session: AsyncSession, seat_ids: list[uuid.UUID]
) -> dict[uuid.UUID, set[uuid.UUID]]:
    """每位玩家先后待过的桌位会话：换桌、并桌会改玩家当前的会话，这里连之前的也算（S35 §4.4）。"""
    out: dict[uuid.UUID, set[uuid.UUID]] = {}
    if seat_ids:
        rows = await session.execute(
            select(SeatEvent.seat_id, SeatEvent.table_session_id)
            .where(SeatEvent.seat_id.in_(seat_ids))
            .union(select(Seat.id, Seat.table_session_id).where(Seat.id.in_(seat_ids)))
        )
        for seat_id, ts_id in rows.all():
            out.setdefault(seat_id, set()).add(ts_id)
    return out


async def session_bindings(
    session: AsyncSession, table_session_ids: list[uuid.UUID]
) -> list[Binding]:
    """这些桌位会话里当前绑定了用户、未被移除的玩家。"""
    if not table_session_ids:
        return []
    rows = await session.scalars(
        select(Seat).where(
            Seat.table_session_id.in_(table_session_ids),
            Seat.user_id.is_not(None),
            Seat.status != REMOVED,
        )
    )
    return [_binding(s) for s in rows]


async def users_with_seats(session: AsyncSession, first: date, last: date) -> list[uuid.UUID]:
    """营业日在 [first, last] 内有绑定玩家的用户（生成报告用）。"""
    rows = await session.scalars(
        select(Seat.user_id)
        .where(
            Seat.store_id == current_store_id(),
            Seat.business_day.between(first, last),
            Seat.user_id.is_not(None),
            Seat.status != REMOVED,
        )
        .distinct()
    )
    return [u for u in rows if u]


@dataclass(frozen=True)
class VisitSummary:
    first_day: date
    last_day: date
    days_in_window: int  # window_start 起不同营业日数


async def visit_summary(session: AsyncSession, window_start: date) -> dict[uuid.UUID, VisitSummary]:
    """每个当前绑定过玩家（未被移除）的用户：首次、最近到店营业日，窗口内到店天数（S13b）。"""
    rows = await session.execute(
        select(
            Seat.user_id,
            func.min(Seat.business_day),
            func.max(Seat.business_day),
            func.count(func.distinct(Seat.business_day)).filter(Seat.business_day >= window_start),
        )
        .where(
            Seat.store_id == current_store_id(),
            Seat.user_id.is_not(None),
            Seat.status != REMOVED,
        )
        .group_by(Seat.user_id)
    )
    return {u: VisitSummary(a, b, n) for u, a, b, n in rows.all() if u}


@dataclass(frozen=True)
class Tablemate:
    user_id: uuid.UUID
    label: str  # 座位号


@dataclass(frozen=True)
class Tablemates:
    table_session_id: uuid.UUID
    others: tuple[Tablemate, ...]


async def was_seated(session: AsyncSession, user_id: uuid.UUID, day: date) -> bool:
    """这位顾客这个营业日入过座，或现在还在座（S35：离桌后仍能把分算完）。"""
    found = await session.scalar(
        select(Seat.id)
        .where(
            Seat.store_id == current_store_id(),
            Seat.user_id == user_id,
            or_(
                Seat.status.in_(BILLING_STATUSES),
                and_(Seat.business_day == day, Seat.status != REMOVED),
            ),
        )
        .limit(1)
    )
    return found is not None


async def tablemates(session: AsyncSession, user_id: uuid.UUID) -> Tablemates | None:
    """用户当前计费中玩家所在桌位会话里，其他已绑定、计费中的顾客（S13c 对局记录）。"""
    mine = await session.scalar(
        select(Seat).where(Seat.user_id == user_id, Seat.status.in_(BILLING_STATUSES))
    )
    if mine is None:
        return None
    rows = await session.execute(
        select(Seat.user_id, Seat.label)
        .where(
            Seat.table_session_id == mine.table_session_id,
            Seat.user_id.is_not(None),
            Seat.user_id != user_id,
            Seat.status.in_(BILLING_STATUSES),
        )
        .order_by(Seat.label)
    )
    return Tablemates(
        mine.table_session_id, tuple(Tablemate(u, label) for u, label in rows.all() if u)
    )


@dataclass(frozen=True)
class SeatSpan:
    seat_id: uuid.UUID
    table_session_id: uuid.UUID  # 最终所在的桌位会话
    started_at: datetime
    end_at: datetime | None  # 计费截止；还在计时为空


async def seat_spans(session: AsyncSession, seat_ids: list[uuid.UUID]) -> list[SeatSpan]:
    """这些玩家的计时区间和所在桌位会话（S17 回本分摊用；被移除的不返回）。"""
    if not seat_ids:
        return []
    rows = await session.execute(
        select(
            Seat.id,
            Seat.table_session_id,
            Seat.started_at,
            func.coalesce(Seat.billing_end_at, Seat.closed_at),
        ).where(Seat.id.in_(seat_ids), Seat.status != REMOVED)
    )
    return [SeatSpan(*r) for r in rows.all()]
