"""入桌登记与身份绑定（core-flow v2 R1、R3、R5、R6、R9~R11、R35；S4 spec §4.1~§4.3）。

- 入桌登记只由店员操作：生成 N 个玩家，从登记时计时；给空闲桌登记即锁桌；人数不受容量限制。
- 绑定只记录"这个玩家是谁"，不改变 started_at。店员扫会员码，或顾客扫桌位码按编号自选。
"""

import uuid
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound, Unauthorized
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.plt.service import audit
from app.ses.models import (
    ACTIVE,
    BY_STAFF,
    BY_USER,
    EV_ADDED,
    EV_BOUND,
    EV_UNBOUND,
    OPEN,
    Seat,
    TableSession,
)
from app.ses.schemas import (
    BindIn,
    CustomerBindIn,
    MySeatOut,
    RegisterIn,
    SessionOut,
    SwapIn,
    UnbindIn,
)
from app.ses.service import reservation_links
from app.ses.service.common import (
    add_seat_event,
    check_in_service,
    ensure_not_seated,
    flush_or_conflict,
    ids,
    load_session,
    lock_sessions_of,
    next_labels,
    next_seq_no,
    open_session_of_table,
    publish,
    require_active,
    run_bind_checks,
    session_out,
)
from app.str import service as str_service
from app.txn import service as txn


def _require_staff(actor: Principal) -> uuid.UUID:
    if actor.staff_id is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以操作")
    return actor.staff_id


# ---------- 入桌登记（含锁桌） ----------


async def register_players(
    session: AsyncSession, table_id: uuid.UUID, data: RegisterIn, *, actor: Principal
) -> SessionOut:
    """店员入桌登记（R1、R3、R6）：生成 count 个玩家并从现在计时；空闲桌先锁桌。

    identity_codes 依次绑定到新玩家；任何一个码无效，整次登记失败。
    """
    staff_id = _require_staff(actor)
    if len(data.identity_codes) > data.count:
        raise AppError("SES_TOO_MANY_CODES", "扫的会员码比登记人数多", status_code=400)
    table = await str_service.hold_table(session, table_id)
    check_in_service(table)

    # 先解析会员码（失败就整体失败，不留下一半）
    if len(set(data.identity_codes)) < len(data.identity_codes):
        raise Conflict("SES_DUPLICATE_USER", "同一个顾客的会员码扫了两次")
    # 按固定顺序作废，两个店员交叉扫同样的码时不会互相等待（S45）；绑定仍按扫码顺序
    found = {
        code: (await iam_service.consume_code(session, code)).id
        for code in sorted(data.identity_codes)
    }
    users: list[uuid.UUID] = []
    for code in data.identity_codes:
        user_id = found[code]
        if user_id in users:
            raise Conflict("SES_DUPLICATE_USER", "同一个顾客的会员码扫了两次")
        await ensure_not_seated(session, user_id)
        await run_bind_checks(session, user_id)
        users.append(user_id)
    link = _arrival_link(data)
    if link:
        await reservation_links.check_arrivable(session, *link)

    now = clock.now()
    await txn.ensure_tables_priced(session, [table.id], started_at=now, seat=None)
    ts = await open_session_of_table(session, table.id, lock=True)
    locked = ts is None
    if ts is None:
        if not actor.has("ses.table.lock"):
            raise Forbidden("CORE_PERMISSION_DENIED", "没有锁桌权限（ses.table.lock）")
        await _check_held(session, table.id, data)
        ts = TableSession(
            id=new_id(),
            store_id=current_store_id(),
            table_id=table.id,
            status=OPEN,
            locked_at=now,
            locked_by=staff_id,
            version=1,
        )
        session.add(ts)
        await flush_or_conflict(session)

    day, labels = await next_labels(session, table, data.count, now)
    seq = await next_seq_no(session, ts.id)
    seats = [
        Seat(
            id=new_id(),
            store_id=ts.store_id,
            table_session_id=ts.id,
            seq_no=seq + i,
            business_day=day,
            label=label,
            status=ACTIVE,
            started_at=now,
            added_by=staff_id,
            version=1,
        )
        for i, label in enumerate(labels)
    ]
    for seat, user_id in zip(seats, users, strict=False):
        seat.user_id, seat.bound_at, seat.bound_by = user_id, now, BY_STAFF
    session.add_all(seats)
    ts.version += 1
    await flush_or_conflict(session)

    for seat in seats:
        add_seat_event(session, seat, EV_ADDED, actor, now, {"label": seat.label})
    if locked:
        await publish(
            session,
            ts,
            "TABLE_LOCKED",
            {
                "table_session_id": str(ts.id),
                "table_id": str(ts.table_id),
                "seat_ids": ids(seats),
                "links": [{"type": link[0], "id": str(link[1])}] if link else [],
            },
            actor=actor,
        )
    else:
        await publish(
            session,
            ts,
            "SEAT_ADDED",
            {
                "table_session_id": str(ts.id),
                "seat_ids": ids(seats),
                "started_at": now.isoformat(),
            },
            actor=actor,
        )
    for seat in seats:
        if seat.user_id is not None:
            await _bound(session, ts, seat, actor)
    if link:
        await reservation_links.mark_arrived(session, *link, ts.id, actor)
    await session.flush()
    return await session_out(session, ts)


def _arrival_link(data: RegisterIn) -> tuple[str, uuid.UUID] | None:
    if data.reservation_id:
        return reservation_links.RESERVATION, data.reservation_id
    if data.party_id:
        return reservation_links.PARTY, data.party_id
    return None


async def _check_held(session: AsyncSession, table_id: uuid.UUID, data: RegisterIn) -> None:
    """登记到被别的预约预留的空闲桌要二次确认（S7a spec §4.2）。"""
    held = (await reservation_links.held_tables(session)).get(table_id)
    if held is None or held.reservation_id == data.reservation_id or data.confirm_held:
        return
    tz = ZoneInfo((await str_service.get_store(session)).timezone)
    at = held.start_at.astimezone(tz).strftime("%H:%M")
    raise Conflict(
        "SES_TABLE_HELD",
        f"此桌 {at} 已预定（{held.party_size} 人），确定继续登记？",
        details={
            "reservation_id": str(held.reservation_id),
            "start_at": held.start_at.isoformat(),
            "party_size": held.party_size,
            "at": at,
        },
    )


# ---------- 绑定 ----------


async def _bound(session: AsyncSession, ts: TableSession, seat: Seat, actor: Principal) -> None:
    add_seat_event(
        session,
        seat,
        EV_BOUND,
        actor,
        seat.bound_at or clock.now(),
        {"user_id": str(seat.user_id), "by": seat.bound_by},
    )
    await publish(
        session,
        ts,
        "SEAT_BOUND",
        {"seat_id": str(seat.id), "user_id": str(seat.user_id), "by": seat.bound_by},
        actor=actor,
        extra_refs={"seat_id": str(seat.id), "user_id": str(seat.user_id)},
    )


async def _unbound(
    session: AsyncSession,
    ts: TableSession,
    seat: Seat,
    user_id: uuid.UUID,
    reason: str,
    actor: Principal,
) -> None:
    add_seat_event(
        session, seat, EV_UNBOUND, actor, clock.now(), {"user_id": str(user_id), "reason": reason}
    )
    await publish(
        session,
        ts,
        "SEAT_UNBOUND",
        {"seat_id": str(seat.id), "user_id": str(user_id), "reason": reason},
        actor=actor,
        extra_refs={"seat_id": str(seat.id), "user_id": str(user_id)},
    )


async def _bind(
    session: AsyncSession,
    ts: TableSession,
    seat: Seat,
    user_id: uuid.UUID,
    *,
    by: str,
    actor: Principal,
) -> None:
    """把用户绑定到一个计费中、未绑定的玩家（调用方已锁住 ts 和 seat）。不改变 started_at。"""
    require_active(seat)
    await iam_service.require_user(session, user_id)
    if seat.user_id is not None:
        raise Conflict("SES_SEAT_TAKEN", f"{seat.label} 已经绑定了别人，请刷新后重选")
    await ensure_not_seated(session, user_id)
    await run_bind_checks(session, user_id)
    seat.user_id, seat.bound_at, seat.bound_by = user_id, clock.now(), by
    seat.version += 1
    ts.version += 1
    await flush_or_conflict(session)
    await _bound(session, ts, seat, actor)
    await session.flush()


async def bind_by_staff(
    session: AsyncSession, seat_id: uuid.UUID, data: BindIn, *, actor: Principal
) -> SessionOut:
    """店员扫顾客会员码，绑定到选中的玩家（R10）。扫码后前端已让店员确认（硬性规则 7）。"""
    _require_staff(actor)
    user = await iam_service.consume_code(session, data.identity_code)
    sessions, (seat,) = await lock_sessions_of(session, [seat_id])
    ts = sessions[seat.table_session_id]
    await _bind(session, ts, seat, user.id, by=BY_STAFF, actor=actor)
    return await session_out(session, ts)


async def bind_by_customer(
    session: AsyncSession, token: str, data: CustomerBindIn, *, principal: Principal
) -> MySeatOut:
    """顾客扫桌位码，按访客编号选一个本桌未绑定的玩家（"就是我"）。必须带有效的桌位令牌。"""
    if principal.user_id is None:
        raise Unauthorized("CORE_AUTH_REQUIRED", "请先登录")
    public = await str_service.resolve_tag(session, token)
    table = await str_service.get_table(session, public.id)
    check_in_service(table)
    ts = await open_session_of_table(session, table.id, lock=True)
    if ts is None:
        raise Conflict("SES_TABLE_NOT_LOCKED", f"{table.code} 还没有开台，请联系店员")
    seat = await session.get(Seat, data.seat_id, with_for_update=True)
    if seat is None or seat.table_session_id != ts.id:
        raise NotFound("SES_SEAT_NOT_FOUND", "这张桌上没有这个编号，请刷新后重选")
    await _bind(session, ts, seat, principal.user_id, by=BY_USER, actor=principal)
    return MySeatOut(
        seat_id=seat.id,
        label=seat.label,
        table_id=table.id,
        table_code=table.code,
        started_at=seat.started_at,
        server_time=clock.now(),
    )


async def unbind(
    session: AsyncSession, seat_id: uuid.UUID, data: UnbindIn, *, actor: Principal
) -> SessionOut:
    """解除绑定（绑错了人）：玩家变回访客，计时不变（R4）。需原因、留审计。"""
    _require_staff(actor)
    sessions, (seat,) = await lock_sessions_of(session, [seat_id])
    ts = sessions[seat.table_session_id]
    require_active(seat)
    if seat.user_id is None:
        raise Conflict("SES_SEAT_NOT_BOUND", f"{seat.label} 没有绑定任何人")
    old = seat.user_id
    seat.user_id = seat.bound_at = seat.bound_by = None
    seat.version += 1
    ts.version += 1
    await session.flush()
    await _unbound(session, ts, seat, old, data.reason, actor)
    await audit.record(
        session,
        actor=actor,
        action="ses.seat.unbind",
        target_type="seat",
        target_id=seat.id,
        before={"user_id": str(old)},
        after={"user_id": None},
        reason=data.reason,
    )
    return await session_out(session, ts)


def _pair(a: Seat, b: Seat) -> dict[str, str | None]:
    return {s_name: str(s.user_id) if s.user_id else None for s_name, s in (("a", a), ("b", b))}


async def swap_binding(session: AsyncSession, data: SwapIn, *, actor: Principal) -> SessionOut:
    """调换同一会话里两个计费中玩家的绑定；开始时间都不变（R4）。需原因、留审计。"""
    _require_staff(actor)
    if data.seat_a == data.seat_b:
        raise AppError("SES_SWAP_SAME_SEAT", "请选择两个不同的玩家", status_code=400)
    sessions, (a, b) = await lock_sessions_of(session, [data.seat_a, data.seat_b])
    if a.table_session_id != b.table_session_id:
        raise Conflict(
            "SES_SWAP_CROSS_TABLE", "只能在同一桌的玩家之间调换；跨桌请先解除绑定再重新绑定"
        )
    ts = sessions[a.table_session_id]
    require_active(a)
    require_active(b)
    if a.user_id is None and b.user_id is None:
        raise Conflict("SES_SEAT_NOT_BOUND", "两个玩家都没有绑定，无需调换")
    now = clock.now()
    before = {
        "a": str(a.user_id) if a.user_id else None,
        "b": str(b.user_id) if b.user_id else None,
    }
    ua, ub = a.user_id, b.user_id
    # 先都置空再交叉写回，避免中间状态撞上"一人一个计费中玩家"的唯一索引
    for s in (a, b):
        s.user_id = s.bound_at = s.bound_by = None
    await session.flush()
    for s, old in ((a, ua), (b, ub)):
        if old is not None:
            await _unbound(session, ts, s, old, data.reason, actor)
    for s, new in ((a, ub), (b, ua)):
        if new is not None:
            s.user_id, s.bound_at, s.bound_by = new, now, BY_STAFF
        s.version += 1
    ts.version += 1
    await flush_or_conflict(session)
    for s in (a, b):
        if s.user_id is not None:
            await _bound(session, ts, s, actor)
    await audit.record(
        session,
        actor=actor,
        action="ses.seat.swap_binding",
        target_type="table_session",
        target_id=ts.id,
        before=before,
        after={
            "a": str(a.user_id) if a.user_id else None,
            "b": str(b.user_id) if b.user_id else None,
        },
        reason=data.reason,
    )
    return await session_out(session, ts)


async def get_session(session: AsyncSession, session_id: uuid.UUID) -> SessionOut:
    return await session_out(session, await load_session(session, session_id), timeline=True)
