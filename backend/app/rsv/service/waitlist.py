"""等位（RSV-11，S12a spec §3、§4）：取号、叫号、入座、过号、取消、定时过号。

- 号码按门店 + 营业日递增：分配时用事务级 advisory 锁串行；(store, day, number) 唯一兜底。
- 每人同时只有一个等待中 / 已叫号的号：部分唯一索引兜底。
- 状态变更先锁行（FOR UPDATE）。通知由事件订阅者发送（hooks.py），不在业务事务里发。
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.plt.service import audit, events
from app.rsv.models import (
    WL_ACTIVE,
    WL_CALLED,
    WL_CANCELLED,
    WL_EXPIRED,
    WL_SEATED,
    WL_WAITING,
    WaitlistTicket,
)
from app.rsv.schemas import (
    CancelIn,
    StaffWaitlistIn,
    WaitlistIn,
    WaitlistOut,
    WaitlistSummary,
)
from app.rsv.service.reservations import MANAGE, SYSTEM, _lock_key, get_settings
from app.str import service as str_service
from app.txn import service as txn

RECENT_ENDED = 50

# 结束原因
TIMEOUT = "TIMEOUT"
SKIPPED = "SKIPPED"
DAY_END = "DAY_END"
BY_USER = "USER"
BY_STAFF = "STAFF"
USER_DELETED = "USER_DELETED"


# ---------- 读取 ----------


async def _today(session: AsyncSession) -> date:
    return await str_service.business_day(session)


async def _load(session: AsyncSession, tid: uuid.UUID, *, lock: bool = False) -> WaitlistTicket:
    stmt = select(WaitlistTicket).where(
        WaitlistTicket.id == tid, WaitlistTicket.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("RSV_WAITLIST_NOT_FOUND", "等位号不存在")
    return row


async def _active_numbers(session: AsyncSession, day: date) -> list[int]:
    rows = await session.scalars(
        select(WaitlistTicket.number).where(
            WaitlistTicket.store_id == current_store_id(),
            WaitlistTicket.business_day == day,
            WaitlistTicket.status.in_(WL_ACTIVE),
        )
    )
    return list(rows)


async def _outs(
    session: AsyncSession, rows: list[WaitlistTicket], *, with_code: bool
) -> list[WaitlistOut]:
    active: dict[date, list[int]] = {}
    for t in rows:
        if t.status in WL_ACTIVE and t.business_day not in active:
            active[t.business_day] = await _active_numbers(session, t.business_day)
    codes: dict[uuid.UUID, str] = {}
    if with_code:
        for uid in {t.user_id for t in rows if t.user_id}:
            u = await iam.get_user_brief(session, uid)
            if u is not None:
                codes[uid] = u.code
    return [
        WaitlistOut(
            id=t.id,
            number=t.number,
            party_size=t.party_size,
            status=t.status,  # type: ignore[arg-type]
            ahead=sum(1 for n in active.get(t.business_day, []) if n < t.number)
            if t.status in WL_ACTIVE
            else 0,
            note=t.note,
            user_code=codes.get(t.user_id) if t.user_id else None,
            by_staff=t.created_by is not None,
            called_at=t.called_at,
            call_deadline_at=t.call_deadline_at,
            ended_at=t.ended_at,
            end_reason=t.end_reason,
            created_at=t.created_at,
            version=t.version,
        )
        for t in rows
    ]


async def summary(session: AsyncSession) -> WaitlistSummary:
    s = await get_settings(session)
    return WaitlistSummary(
        enabled=s.waitlist_enabled,
        waiting=len(await _active_numbers(session, await _today(session))),
    )


async def waiting_count(session: AsyncSession) -> int:
    """今天等待中（未叫号）的组数：桌位释放时决定要不要提醒店员。"""
    n = await session.scalar(
        select(func.count())
        .select_from(WaitlistTicket)
        .where(
            WaitlistTicket.store_id == current_store_id(),
            WaitlistTicket.business_day == await _today(session),
            WaitlistTicket.status == WL_WAITING,
        )
    )
    return n or 0


async def mine(session: AsyncSession, user_id: uuid.UUID) -> WaitlistOut | None:
    row = await session.scalar(
        select(WaitlistTicket).where(
            WaitlistTicket.store_id == current_store_id(),
            WaitlistTicket.user_id == user_id,
            WaitlistTicket.status.in_(WL_ACTIVE),
        )
    )
    return (await _outs(session, [row], with_code=False))[0] if row else None


async def today_queue(session: AsyncSession) -> list[WaitlistOut]:
    """店员看的今天队列：等待中、已叫号在前（按号码），之后是最近结束的。"""
    base = select(WaitlistTicket).where(
        WaitlistTicket.store_id == current_store_id(),
        WaitlistTicket.business_day == await _today(session),
    )
    active = await session.scalars(
        base.where(WaitlistTicket.status.in_(WL_ACTIVE)).order_by(WaitlistTicket.number)
    )
    ended = await session.scalars(
        base.where(WaitlistTicket.status.not_in(WL_ACTIVE))
        .order_by(WaitlistTicket.ended_at.desc(), WaitlistTicket.number.desc())
        .limit(RECENT_ENDED)
    )
    return await _outs(session, [*active, *ended], with_code=True)


# ---------- 事件 ----------


async def _publish(
    session: AsyncSession, t: WaitlistTicket, type_: str, actor: Principal, **extra: object
) -> None:
    await events.publish(
        session,
        type_,
        {
            "ticket_id": str(t.id),
            "number": t.number,
            "party_size": t.party_size,
            "business_day": t.business_day.isoformat(),
            "user_id": str(t.user_id) if t.user_id else None,
            "status": t.status,
            **extra,
        },
        entity_refs={"waitlist_ticket_id": str(t.id)},
        entity_key=f"waitlist:{t.id}",
        actor=actor,
    )


async def _audit(
    session: AsyncSession,
    t: WaitlistTicket,
    action: str,
    actor: Principal,
    before: str | None,
    reason: str | None = None,
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=f"rsv.waitlist.{action}",
        target_type="waitlist_ticket",
        target_id=t.id,
        reason=reason,
        before={"status": before} if before else None,
        after={"status": t.status, "number": t.number},
    )


# ---------- 取号 ----------


async def _check_open(session: AsyncSession) -> date:
    day = await _today(session)
    hours = await str_service.business_hours_on(session, day)
    now = clock.now()
    if hours is None or not hours[0] <= now < hours[1]:
        raise Conflict("RSV_WAITLIST_CLOSED", "现在不在营业时间，不能取号")
    return day


async def _take(
    session: AsyncSession,
    *,
    party_size: int,
    user_id: uuid.UUID | None,
    note: str | None,
    actor: Principal,
) -> WaitlistTicket:
    s = await get_settings(session)
    if party_size > s.max_party_size:
        raise AppError("RSV_PARTY_SIZE_INVALID", f"人数最多 {s.max_party_size} 人")
    day = await _check_open(session)
    await _lock_key(session, f"rsv.waitlist:{current_store_id()}:{day.isoformat()}")
    if user_id is not None:
        existing = await session.scalar(
            select(WaitlistTicket.id).where(
                WaitlistTicket.user_id == user_id, WaitlistTicket.status.in_(WL_ACTIVE)
            )
        )
        if existing is not None:
            raise Conflict("RSV_WAITLIST_ALREADY", "你已经有一个等位号了")
    last = await session.scalar(
        select(func.max(WaitlistTicket.number)).where(
            WaitlistTicket.store_id == current_store_id(), WaitlistTicket.business_day == day
        )
    )
    now = clock.now()
    t = WaitlistTicket(
        id=new_id(),
        store_id=current_store_id(),
        business_day=day,
        number=(last or 0) + 1,
        user_id=user_id,
        party_size=party_size,
        note=note or None,
        status=WL_WAITING,
        created_by=actor.staff_id if user_id is None else None,
        created_at=now,
        version=1,
    )
    session.add(t)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:  # 并发取号：部分唯一索引兜底
        raise Conflict("RSV_WAITLIST_ALREADY", "你已经有一个等位号了") from e
    await _publish(session, t, "WAITLIST_TAKEN", actor, by_staff=user_id is None)
    return t


async def take(session: AsyncSession, data: WaitlistIn, *, actor: Principal) -> WaitlistOut:
    """顾客取号（S12a spec §4.1）。"""
    assert actor.user_id is not None
    s = await get_settings(session)
    if not s.waitlist_enabled:
        raise Conflict("RSV_WAITLIST_CLOSED", "门店暂未开放线上取号，请联系店员")
    if await txn.has_outstanding_debt(session, actor.user_id):
        raise Conflict("RSV_DEBT_OUTSTANDING", "有未补缴的欠款，请先补缴")
    t = await _take(
        session, party_size=data.party_size, user_id=actor.user_id, note=None, actor=actor
    )
    return (await _outs(session, [t], with_code=False))[0]


async def staff_take(
    session: AsyncSession, data: StaffWaitlistIn, *, actor: Principal
) -> WaitlistOut:
    """店员代客取号：不关联顾客，不检查欠款；等位关闭时也可以。"""
    t = await _take(session, party_size=data.party_size, user_id=None, note=data.note, actor=actor)
    await _audit(session, t, "take", actor, None)
    return (await _outs(session, [t], with_code=True))[0]


# ---------- 店员操作 ----------


def _state_error(what: str) -> Conflict:
    return Conflict("RSV_WAITLIST_STATE", f"这个号现在不能{what}")


def _end(t: WaitlistTicket, status: str, reason: str) -> None:
    t.status = status
    t.end_reason = reason
    t.ended_at = clock.now()
    t.version += 1


async def call(session: AsyncSession, tid: uuid.UUID, *, actor: Principal) -> WaitlistOut:
    """叫号 / 再次叫号：截止时间 = 现在 + waitlist_call_minutes。"""
    t = await _load(session, tid, lock=True)
    if t.status not in WL_ACTIVE:
        raise _state_error("叫号")
    s = await get_settings(session)
    before = t.status
    now = clock.now()
    t.status = WL_CALLED
    t.called_at = now
    t.call_deadline_at = now + timedelta(minutes=s.waitlist_call_minutes)
    t.version += 1
    await session.flush()
    await _publish(
        session,
        t,
        "WAITLIST_CALLED",
        actor,
        call_deadline_at=t.call_deadline_at.isoformat(),
        again=before == WL_CALLED,
    )
    await _audit(session, t, "call", actor, before)
    return (await _outs(session, [t], with_code=True))[0]


async def seat(session: AsyncSession, tid: uuid.UUID, *, actor: Principal) -> WaitlistOut:
    t = await _load(session, tid, lock=True)
    if t.status not in WL_ACTIVE:
        raise _state_error("入座")
    before = t.status
    _end(t, WL_SEATED, "SEATED")
    await session.flush()
    await _publish(session, t, "WAITLIST_SEATED", actor)
    await _audit(session, t, "seat", actor, before)
    return (await _outs(session, [t], with_code=True))[0]


async def skip(session: AsyncSession, tid: uuid.UUID, *, actor: Principal) -> WaitlistOut:
    """过号：只限已叫号的。"""
    t = await _load(session, tid, lock=True)
    if t.status != WL_CALLED:
        raise _state_error("过号")
    _end(t, WL_EXPIRED, SKIPPED)
    await session.flush()
    await _publish(session, t, "WAITLIST_EXPIRED", actor, reason=SKIPPED)
    await _audit(session, t, "skip", actor, WL_CALLED)
    return (await _outs(session, [t], with_code=True))[0]


async def cancel(
    session: AsyncSession, tid: uuid.UUID, data: CancelIn, *, actor: Principal
) -> WaitlistOut:
    t = await _load(session, tid, lock=True)
    own = actor.user_id is not None and actor.user_id == t.user_id
    staff = actor.is_staff and actor.has(MANAGE)
    if not own and not staff:
        raise Forbidden("RSV_NOT_OWNER", "只有本人或店员能取消等位")
    if t.status not in WL_ACTIVE:
        raise _state_error("取消")
    by = BY_USER if own else BY_STAFF
    if by == BY_STAFF and not data.reason:
        raise AppError("RSV_REASON_REQUIRED", "店员取消要填写原因")
    before = t.status
    _end(t, WL_CANCELLED, by)
    await session.flush()
    await _publish(session, t, "WAITLIST_CANCELLED", actor, reason=by)
    if by == BY_STAFF:
        await _audit(session, t, "cancel", actor, before, reason=data.reason)
    return (await _outs(session, [t], with_code=by == BY_STAFF))[0]


# ---------- 系统 ----------


async def sweep(session: AsyncSession) -> int:
    """定时任务：叫号超时 → 过号（TIMEOUT）；昨天及更早营业日剩下的 → 过号（DAY_END）。"""
    today = await _today(session)
    now = clock.now()
    rows = await session.scalars(
        select(WaitlistTicket)
        .where(
            WaitlistTicket.store_id == current_store_id(),
            WaitlistTicket.status.in_(WL_ACTIVE),
        )
        .where(
            (WaitlistTicket.business_day < today)
            | ((WaitlistTicket.status == WL_CALLED) & (WaitlistTicket.call_deadline_at <= now))
        )
        .with_for_update(skip_locked=True)
    )
    n = 0
    for t in list(rows):
        reason = DAY_END if t.business_day < today else TIMEOUT
        _end(t, WL_EXPIRED, reason)
        await session.flush()
        await _publish(session, t, "WAITLIST_EXPIRED", SYSTEM, reason=reason)
        n += 1
    return n


async def on_user_deleted(session: AsyncSession, user_id: uuid.UUID) -> None:
    """顾客注销：取消当前号（privacy.md）。"""
    rows = await session.scalars(
        select(WaitlistTicket)
        .where(WaitlistTicket.user_id == user_id, WaitlistTicket.status.in_(WL_ACTIVE))
        .with_for_update()
    )
    for t in list(rows):
        _end(t, WL_CANCELLED, USER_DELETED)
        await session.flush()
        await _publish(session, t, "WAITLIST_CANCELLED", SYSTEM, reason=USER_DELETED)
