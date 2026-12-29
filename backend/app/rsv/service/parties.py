"""拼团（RSV-05~09，S7b spec §3、§4）：发起、加入、退出、取消、大厅、截止、到店。

- 加入、退出、取消先锁拼团行（FOR UPDATE），成员数在行锁内维护；
  (party_id, user_id) WHERE JOINED 的部分唯一索引兜底防重复加入。
- 每人同时发起的条数用事务级 advisory 锁防并发。
- 成团、取消提醒由事件订阅者经 PLT 通知端口发送（hooks.py），不在业务事务里发。
"""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.iam import service as iam
from app.plt.service import audit, events
from app.rsv.models import (
    BY_STAFF,
    BY_SYSTEM,
    BY_USER,
    JOINED,
    LEFT,
    PARTY_ACTIVE,
    PARTY_CANCELLED,
    PARTY_COMPLETED,
    PARTY_CONFIRMED,
    PARTY_OPEN,
    Party,
    PartyMember,
)
from app.rsv.schemas import CancelIn, PartyIn, PartyMemberOut, PartyOut, TitleRef
from app.rsv.service.reservations import (
    MANAGE,
    RECENT_DAYS,
    SYSTEM,
    _check_time,
    _lock_key,
    get_settings,
)
from app.str import service as str_service
from app.txn import service as txn

DEFAULT_NICK = "玩家"


# ---------- 读取与展示 ----------


async def _load(session: AsyncSession, pid: uuid.UUID, *, lock: bool = False) -> Party:
    stmt = select(Party).where(Party.id == pid, Party.store_id == current_store_id())
    if lock:
        stmt = stmt.with_for_update()
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("RSV_PARTY_NOT_FOUND", "拼团不存在")
    return row


async def _members(
    session: AsyncSession, pids: list[uuid.UUID]
) -> dict[uuid.UUID, list[PartyMember]]:
    out: dict[uuid.UUID, list[PartyMember]] = {p: [] for p in pids}
    if not pids:
        return out
    rows = await session.scalars(
        select(PartyMember)
        .where(PartyMember.party_id.in_(pids), PartyMember.status == JOINED)
        .order_by(PartyMember.joined_at, PartyMember.id)
    )
    for m in rows:
        out[m.party_id].append(m)
    return out


async def outs(
    session: AsyncSession,
    rows: list[Party],
    *,
    viewer: uuid.UUID | None,
    with_members: bool = False,
) -> list[PartyOut]:
    if not rows:
        return []
    members = await _members(session, [p.id for p in rows])
    names = await gam.title_names(session, list({p.title_id for p in rows if p.title_id}))
    uids = {p.organizer_user_id for p in rows}
    if with_members:
        uids |= {m.user_id for ms in members.values() for m in ms}
    nicks: dict[uuid.UUID, str] = {}
    for uid in uids:
        u = await iam.get_user_brief(session, uid)
        nicks[uid] = (u.nickname if u else None) or DEFAULT_NICK
    out = []
    for p in rows:
        ms = members[p.id]
        title = (
            TitleRef(id=p.title_id, name=names[p.title_id])
            if p.title_id and p.title_id in names
            else None
        )
        out.append(
            PartyOut(
                id=p.id,
                title=title,
                start_at=p.start_at,
                end_at=p.end_at,
                minutes=int((p.end_at - p.start_at).total_seconds() // 60),
                min_size=p.min_size,
                max_size=p.max_size,
                member_count=p.member_count,
                full=p.member_count >= p.max_size,
                experience=p.experience,  # type: ignore[arg-type]
                beginner_friendly=p.beginner_friendly,
                intro=p.intro,
                organizer_nickname=nicks[p.organizer_user_id],
                deadline_at=p.deadline_at,
                status=p.status,  # type: ignore[arg-type]
                cancel_reason=p.cancel_reason,
                cancelled_by=p.cancelled_by,
                joined=viewer is not None and any(m.user_id == viewer for m in ms),
                organizer=viewer == p.organizer_user_id,
                members=[
                    PartyMemberOut(
                        nickname=nicks[m.user_id],
                        organizer=m.user_id == p.organizer_user_id,
                        me=m.user_id == viewer,
                    )
                    for m in ms
                ]
                if with_members
                else None,
                status_at=p.status_at,
                created_at=p.created_at,
            )
        )
    return out


async def detail(session: AsyncSession, pid: uuid.UUID, *, viewer: uuid.UUID | None) -> PartyOut:
    p = await _load(session, pid)
    return (await outs(session, [p], viewer=viewer, with_members=True))[0]


async def lobby(
    session: AsyncSession,
    *,
    viewer: uuid.UUID | None,
    day: date | None = None,
    title_id: uuid.UUID | None = None,
    beginner_friendly: bool | None = None,
    has_spots: bool = False,
) -> list[PartyOut]:
    """组局大厅：开始时间在未来的 OPEN / CONFIRMED 拼团（S7b spec §4.3）。"""
    stmt = select(Party).where(
        Party.store_id == current_store_id(),
        Party.status.in_(PARTY_ACTIVE),
        Party.start_at > clock.now(),
    )
    if day is not None:
        start, end = await str_service.day_bounds(session, day)
        stmt = stmt.where(Party.start_at >= start, Party.start_at < end)
    if title_id is not None:
        stmt = stmt.where(Party.title_id == title_id)
    if beginner_friendly:
        stmt = stmt.where(Party.beginner_friendly.is_(True))
    if has_spots:
        stmt = stmt.where(Party.member_count < Party.max_size, Party.deadline_at > clock.now())
    rows = await session.scalars(stmt.order_by(Party.start_at, Party.id).limit(100))
    return await outs(session, list(rows), viewer=viewer)


async def my_parties(session: AsyncSession, user_id: uuid.UUID) -> list[PartyOut]:
    """我的拼团：本人发起或加入的（有效的 + 最近 30 天）。"""
    since = clock.now() - timedelta(days=RECENT_DAYS)
    joined = select(PartyMember.party_id).where(
        PartyMember.user_id == user_id, PartyMember.status == JOINED
    )
    rows = await session.scalars(
        select(Party)
        .where(
            Party.store_id == current_store_id(),
            or_(Party.organizer_user_id == user_id, Party.id.in_(joined)),
            or_(Party.status.in_(PARTY_ACTIVE), Party.start_at >= since),
        )
        .order_by(Party.start_at.desc(), Party.id.desc())
        .limit(50)
    )
    return await outs(session, list(rows), viewer=user_id)


async def list_by_day(
    session: AsyncSession, day_start: datetime, day_end: datetime
) -> list[PartyOut]:
    rows = await session.scalars(
        select(Party)
        .where(
            Party.store_id == current_store_id(),
            Party.start_at >= day_start,
            Party.start_at < day_end,
        )
        .order_by(Party.start_at, Party.id)
    )
    return await outs(session, list(rows), viewer=None, with_members=True)


# ---------- 事件 ----------


async def _publish(
    session: AsyncSession, p: Party, type_: str, actor: Principal, **extra: object
) -> None:
    await events.publish(
        session,
        type_,
        {
            "party_id": str(p.id),
            "start_at": p.start_at.isoformat(),
            "member_count": p.member_count,
            "min_size": p.min_size,
            "max_size": p.max_size,
            "title_id": str(p.title_id) if p.title_id else None,
            **extra,
        },
        entity_refs={"party_id": str(p.id)},
        entity_key=f"party:{p.id}",
        actor=actor,
    )


def _set_status(p: Party, status: str) -> None:
    p.status = status
    p.status_at = clock.now()
    p.version += 1


async def member_ids(session: AsyncSession, pid: uuid.UUID) -> list[uuid.UUID]:
    rows = await session.scalars(
        select(PartyMember.user_id).where(PartyMember.party_id == pid, PartyMember.status == JOINED)
    )
    return list(rows)


# ---------- 发起 ----------


async def _check_debt(session: AsyncSession, user_id: uuid.UUID) -> None:
    if await txn.has_outstanding_debt(session, user_id):
        raise Conflict("RSV_DEBT_OUTSTANDING", "有未补缴的欠款，请先补缴")


async def create(session: AsyncSession, data: PartyIn, *, actor: Principal) -> PartyOut:
    assert actor.user_id is not None
    await iam.require_user(session, actor.user_id)
    s = await get_settings(session)
    start, end = await _check_time(session, s, data.start_at, data.minutes)
    deadline = start - timedelta(minutes=s.party_deadline_minutes)
    if deadline <= clock.now():
        raise AppError(
            "RSV_PARTY_TOO_LATE", f"拼团要在开始前 {s.party_deadline_minutes} 分钟截止，时间太近了"
        )
    if data.max_size > s.party_max_size:
        raise AppError("RSV_PARTY_SIZE_INVALID", f"拼团最多 {s.party_max_size} 人")
    if data.title_id is not None:
        names = await gam.title_names(session, [data.title_id], listed_only=True)
        if data.title_id not in names:
            raise AppError("RSV_WISH_INVALID", "桌游不存在或已下架")
    await _check_debt(session, actor.user_id)
    await _lock_key(session, f"rsv.party.user:{actor.user_id}")
    count = await session.scalar(
        select(func.count())
        .select_from(Party)
        .where(Party.organizer_user_id == actor.user_id, Party.status.in_(PARTY_ACTIVE))
    )
    if (count or 0) >= s.party_max_active_per_user:
        raise Conflict(
            "RSV_TOO_MANY", f"最多同时发起 {s.party_max_active_per_user} 个拼团，请先取消不需要的"
        )
    now = clock.now()
    p = Party(
        id=new_id(),
        store_id=current_store_id(),
        organizer_user_id=actor.user_id,
        title_id=data.title_id,
        start_at=start,
        end_at=end,
        min_size=data.min_size,
        max_size=data.max_size,
        experience=data.experience,
        beginner_friendly=data.beginner_friendly,
        intro=data.intro or None,
        deadline_at=deadline,
        status=PARTY_OPEN,
        member_count=1,
        status_at=now,
        created_at=now,
        version=1,
    )
    session.add(p)
    await session.flush()
    session.add(
        PartyMember(id=new_id(), party_id=p.id, user_id=actor.user_id, status=JOINED, joined_at=now)
    )
    await session.flush()
    await _publish(session, p, "PARTY_CREATED", actor)
    return (await outs(session, [p], viewer=actor.user_id, with_members=True))[0]


# ---------- 加入、退出 ----------


def _check_open(p: Party, what: str) -> None:
    if p.status not in PARTY_ACTIVE or clock.now() >= p.deadline_at:
        raise Conflict("RSV_PARTY_CLOSED", f"拼团已截止或已结束，不能{what}")


async def join(session: AsyncSession, pid: uuid.UUID, *, actor: Principal) -> PartyOut:
    assert actor.user_id is not None
    await iam.require_user(session, actor.user_id)
    p = await _load(session, pid, lock=True)
    _check_open(p, "加入")
    existing = await session.scalar(
        select(PartyMember.id).where(
            PartyMember.party_id == pid,
            PartyMember.user_id == actor.user_id,
            PartyMember.status == JOINED,
        )
    )
    if existing is not None:
        raise Conflict("RSV_PARTY_ALREADY_JOINED", "你已经在这个拼团里了")
    if p.member_count >= p.max_size:
        raise Conflict("RSV_PARTY_FULL", "拼团已满")
    await _check_debt(session, actor.user_id)
    session.add(
        PartyMember(
            id=new_id(), party_id=p.id, user_id=actor.user_id, status=JOINED, joined_at=clock.now()
        )
    )
    p.member_count += 1
    p.version += 1
    await session.flush()
    await _publish(session, p, "PARTY_JOINED", actor)
    if p.status == PARTY_OPEN and p.member_count >= p.min_size:
        _set_status(p, PARTY_CONFIRMED)
        await session.flush()
        await _publish(session, p, "PARTY_CONFIRMED", actor)
    return (await outs(session, [p], viewer=actor.user_id, with_members=True))[0]


async def leave(session: AsyncSession, pid: uuid.UUID, *, actor: Principal) -> PartyOut:
    assert actor.user_id is not None
    p = await _load(session, pid, lock=True)
    if p.organizer_user_id == actor.user_id:
        raise Conflict("RSV_PARTY_ORGANIZER", "发起人不能退出，可以取消拼团")
    _check_open(p, "退出")
    m = await session.scalar(
        select(PartyMember)
        .where(
            PartyMember.party_id == pid,
            PartyMember.user_id == actor.user_id,
            PartyMember.status == JOINED,
        )
        .with_for_update()
    )
    if m is None:
        raise Conflict("RSV_PARTY_NOT_MEMBER", "你不在这个拼团里")
    m.status, m.left_at = LEFT, clock.now()
    p.member_count -= 1
    p.version += 1
    await session.flush()
    await _publish(session, p, "PARTY_LEFT", actor)
    if p.status == PARTY_CONFIRMED and p.member_count < p.min_size:
        _set_status(p, PARTY_OPEN)
        await session.flush()
        await _publish(session, p, "PARTY_UNCONFIRMED", actor)
    return (await outs(session, [p], viewer=actor.user_id, with_members=True))[0]


# ---------- 取消 ----------


async def _cancel(
    session: AsyncSession, p: Party, *, by: str, reason: str, actor: Principal
) -> None:
    before = p.status
    _set_status(p, PARTY_CANCELLED)
    p.cancel_reason, p.cancelled_by = reason, by
    await session.flush()
    await _publish(
        session,
        p,
        "PARTY_CANCELLED",
        actor,
        by=by,
        from_status=before,
        actor_user_id=str(actor.user_id) if actor.user_id else None,
    )


async def cancel(
    session: AsyncSession, pid: uuid.UUID, data: CancelIn, *, actor: Principal
) -> PartyOut:
    p = await _load(session, pid, lock=True)
    own = actor.user_id is not None and actor.user_id == p.organizer_user_id
    staff = actor.is_staff and actor.has(MANAGE)
    if not own and not staff:
        raise Forbidden("RSV_NOT_OWNER", "只有发起人或店员能取消拼团")
    if p.status not in PARTY_ACTIVE:
        raise Conflict("RSV_NOT_CANCELLABLE", "这个拼团已结束，不能取消")
    by = BY_USER if own else BY_STAFF
    if by == BY_STAFF and not data.reason:
        raise AppError("RSV_REASON_REQUIRED", "店员取消要填写原因")
    before = p.status
    await _cancel(session, p, by=by, reason=data.reason or "发起人取消", actor=actor)
    if by == BY_STAFF:
        await audit.record(
            session,
            actor=actor,
            action="rsv.party.cancel",
            target_type="party",
            target_id=p.id,
            reason=data.reason,
            before={"status": before},
            after={"status": PARTY_CANCELLED},
        )
    return (await outs(session, [p], viewer=actor.user_id, with_members=True))[0]


async def sweep(session: AsyncSession) -> int:
    """定时任务：截止时仍未成团 → 自动取消（S7b-AC-05）；
    已成团但结束时间已过、没有关联到店 → COMPLETED（未到店，arrived_table_session_id 为空，
    默认规则见 open-questions）。"""
    ended = await session.scalars(
        select(Party)
        .where(
            Party.store_id == current_store_id(),
            Party.status == PARTY_CONFIRMED,
            Party.end_at <= clock.now(),
        )
        .with_for_update(skip_locked=True)
    )
    n = 0
    for p in list(ended):
        _set_status(p, PARTY_COMPLETED)
        await session.flush()
        await _publish(session, p, "PARTY_ENDED", SYSTEM, arrived=False)
        n += 1
    rows = await session.scalars(
        select(Party)
        .where(
            Party.store_id == current_store_id(),
            Party.status == PARTY_OPEN,
            Party.deadline_at <= clock.now(),
        )
        .with_for_update(skip_locked=True)
    )
    for p in list(rows):
        await _cancel(session, p, by=BY_SYSTEM, reason="截止时人数不足", actor=SYSTEM)
        n += 1
    return n


# ---------- 到店（给 SES 用） ----------


async def _today(session: AsyncSession) -> tuple[datetime, datetime]:
    day = await str_service.business_day(session)
    return await str_service.day_bounds(session, day)


async def arrivals(session: AsyncSession) -> list[PartyOut]:
    """今天已成团、待到店的拼团。"""
    start, end = await _today(session)
    rows = await session.scalars(
        select(Party)
        .where(
            Party.store_id == current_store_id(),
            Party.status == PARTY_CONFIRMED,
            Party.start_at >= start,
            Party.start_at < end,
        )
        .order_by(Party.start_at, Party.id)
    )
    return await outs(session, list(rows), viewer=None, with_members=True)


async def _arrivable(session: AsyncSession, pid: uuid.UUID, *, lock: bool) -> Party:
    p = await _load(session, pid, lock=lock)
    start, end = await _today(session)
    if p.status != PARTY_CONFIRMED or not start <= p.start_at < end:
        raise Conflict("RSV_NOT_ARRIVABLE", "这个拼团不能关联：不是今天已成团的拼团")
    return p


async def check_arrivable(session: AsyncSession, pid: uuid.UUID) -> None:
    await _arrivable(session, pid, lock=False)


async def mark_arrived(
    session: AsyncSession, pid: uuid.UUID, *, table_session_id: uuid.UUID, actor: Principal
) -> None:
    """入桌登记关联拼团：同一事务里 CONFIRMED → COMPLETED（S7b-AC-07）。"""
    p = await _arrivable(session, pid, lock=True)
    _set_status(p, PARTY_COMPLETED)
    p.arrived_table_session_id = table_session_id
    await session.flush()
    await _publish(session, p, "PARTY_ARRIVED", actor, table_session_id=str(table_session_id))


async def has_active(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """发起或加入的拼团还没结束（注销前检查，S39）；发起人也是成员。"""
    stmt = (
        select(PartyMember.id)
        .join(Party, Party.id == PartyMember.party_id)
        .where(
            PartyMember.user_id == user_id,
            PartyMember.status == JOINED,
            Party.status.in_(PARTY_ACTIVE),
        )
    )
    return bool(await session.scalar(stmt.limit(1)))
