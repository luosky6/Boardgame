"""锁桌、入桌、代入桌（SES-02~06、SES-14；规格 §4.1、§4.2）。

座位模型：锁桌时按桌位容量生成座位，店员选的座位设为已入桌并开始计时，其余为空座；
顾客扫码选座位绑定——已入桌的继承开始时间，空座从绑定时开始计时。

并发：同一会话上的写操作先锁住 table_session 行，串行执行；
"一桌一个 OPEN 会话"和"一人一个计费中席位"由部分唯一索引兜底。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.plt.service import events
from app.ses.models import (
    ACTIVE,
    BILLING_STATUSES,
    EMPTY,
    EV_ADDED,
    EV_CLAIMED,
    EV_PAYER_CHANGED,
    JOIN,
    LOCK,
    OPEN,
    Seat,
    SeatEvent,
    TableSession,
)
from app.ses.schemas import JoinIn, JoinOnBehalfIn, JoinOut, LockIn, SeatOut, SessionOut
from app.str import service as str_service
from app.str.service import TableOut

MAINTENANCE = "MAINTENANCE"


# ---------- 公共小工具（本模块内其他服务也用） ----------


def actor_of(p: Principal) -> tuple[str, uuid.UUID | None]:
    """席位时间线里的操作人：店员记 staff_id，顾客记 user_id。"""
    if p.is_staff:
        return "STAFF", p.staff_id
    if p.user_id is not None:
        return "USER", p.user_id
    return "SYSTEM", None


def entity_key(ts: TableSession) -> str:
    return f"table_session:{ts.id}"


def refs(ts: TableSession) -> dict[str, str]:
    return {"table_session_id": str(ts.id), "table_id": str(ts.table_id)}


def add_seat_event(
    session: AsyncSession,
    seat: Seat,
    type_: str,
    actor: Principal,
    at: datetime,
    payload: dict[str, Any] | None = None,
) -> None:
    actor_type, actor_id = actor_of(actor)
    session.add(
        SeatEvent(
            id=new_id(),
            seat_id=seat.id,
            table_session_id=seat.table_session_id,
            type=type_,
            actor_type=actor_type,
            actor_id=actor_id,
            payload=payload or {},
            occurred_at=at,
        )
    )


async def flush_or_conflict(session: AsyncSession) -> None:
    """把部分唯一索引的冲突翻译成业务错误（并发时的兜底）。"""
    try:
        await session.flush()
    except IntegrityError as e:
        text = str(e.orig)
        if "uq_table_session_open_table" in text:
            raise Conflict("SES_TABLE_OCCUPIED", "这张桌已被锁定，请刷新后重试") from e
        if "uq_seat_user_billing" in text:
            raise Conflict("SES_ALREADY_SEATED", "该用户已在其他桌计费中") from e
        if "uq_seat_session_seq" in text:
            raise Conflict("SES_SEAT_CONFLICT", "座位已变化，请刷新后重试") from e
        raise


async def load_session(
    session: AsyncSession, session_id: uuid.UUID, *, lock: bool = False
) -> TableSession:
    row = await session.get(TableSession, session_id, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("SES_SESSION_NOT_FOUND", "桌位会话不存在")
    return row


async def open_session_of_table(
    session: AsyncSession, table_id: uuid.UUID, *, lock: bool = False
) -> TableSession | None:
    stmt = select(TableSession).where(
        TableSession.table_id == table_id, TableSession.status == OPEN
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


async def seats_of(
    session: AsyncSession, session_id: uuid.UUID, *, active_only: bool = False
) -> list[Seat]:
    stmt = select(Seat).where(Seat.table_session_id == session_id)
    if active_only:
        stmt = stmt.where(Seat.status == ACTIVE)
    return list((await session.execute(stmt.order_by(Seat.seq_no))).scalars())


async def next_seq_no(session: AsyncSession, session_id: uuid.UUID) -> int:
    current = await session.scalar(
        select(func.max(Seat.seq_no)).where(Seat.table_session_id == session_id)
    )
    return (current or 0) + 1


def check_in_service(table: TableOut) -> None:
    if table.service_status == MAINTENANCE:
        raise Conflict("SES_TABLE_IN_MAINTENANCE", f"{table.code} 停用中，不能使用")


def check_capacity(table: TableOut, total: int, *, allowed: bool) -> None:
    """座位数超出容量时，需要店员二次确认（allow_over_capacity）。顾客只能绑定已有座位。"""
    if total > table.capacity and not allowed:
        raise Conflict(
            "SES_OVER_CAPACITY",
            f"{table.code} 容量 {table.capacity} 人，将有 {total} 个座位，确认超出容量吗？",
            details={"capacity": table.capacity, "seat_count": total},
        )


async def ensure_not_seated(session: AsyncSession, user_id: uuid.UUID) -> None:
    """R5：一个用户同一时间只能有一个计费中的席位。"""
    row = (
        await session.execute(
            select(TableSession.table_id)
            .join(Seat, Seat.table_session_id == TableSession.id)
            .where(Seat.user_id == user_id, Seat.status.in_(BILLING_STATUSES))
        )
    ).first()
    if row is None:
        return
    table = await str_service.get_table(session, row[0])
    raise Conflict(
        "SES_ALREADY_SEATED",
        f"已在 {table.code} 计费中，不能同时加入两张桌",
        details={"table_id": str(table.id), "table_code": table.code},
    )


def session_out(ts: TableSession, seats: list[Seat]) -> SessionOut:
    return SessionOut(
        id=ts.id,
        table_id=ts.table_id,
        status=ts.status,  # type: ignore[arg-type]
        locked_at=ts.locked_at,
        initial_seat_count=ts.initial_seat_count,
        payer_user_id=ts.payer_user_id,
        released_at=ts.released_at,
        release_reason=ts.release_reason,
        seats=[SeatOut.model_validate(s) for s in seats],
        server_time=clock.now(),
    )


async def set_payer(
    session: AsyncSession,
    ts: TableSession,
    new_payer: uuid.UUID,
    *,
    actor: Principal,
    at: datetime,
) -> None:
    """改本桌付款人：原付款人名下（或无主）的未认领席位转到新付款人名下（R10）。"""
    old = ts.payer_user_id
    moved = list(
        (
            await session.execute(
                select(Seat).where(
                    Seat.table_session_id == ts.id,
                    Seat.status == ACTIVE,
                    Seat.user_id.is_(None),
                    Seat.payer_user_id.is_(None) if old is None else Seat.payer_user_id == old,
                )
            )
        ).scalars()
    )
    for seat in moved:
        seat.payer_user_id = new_payer
        seat.version += 1
        add_seat_event(
            session,
            seat,
            EV_PAYER_CHANGED,
            actor,
            at,
            {"from_user_id": str(old) if old else None, "to_user_id": str(new_payer)},
        )
    ts.payer_user_id = new_payer
    ts.version += 1
    await events.publish(
        session,
        "PAYER_CHANGED",
        {
            "table_session_id": str(ts.id),
            "from_user_id": str(old) if old else None,
            "to_user_id": str(new_payer),
            "seat_ids": [str(s.id) for s in moved],
        },
        entity_refs=refs(ts),
        entity_key=entity_key(ts),
        actor=actor,
    )


# ---------- 锁桌 ----------


async def lock_table(session: AsyncSession, data: LockIn, *, actor: Principal) -> SessionOut:
    """店员锁桌（R1）：按容量生成座位，前 M 个设为已入桌、从锁桌时计时，其余为空座。

    指定付款人时，付款人同时绑定 1 号座位（Q1）。
    """
    if actor.staff_id is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以锁桌")
    table = await str_service.get_table(session, data.table_id)
    check_in_service(table)
    if await open_session_of_table(session, table.id) is not None:
        raise Conflict("SES_TABLE_OCCUPIED", f"{table.code} 已被锁定，请刷新后重试")
    check_capacity(table, data.seated_count, allowed=data.allow_over_capacity)
    payer_id: uuid.UUID | None = None
    if data.payer_identity_code:
        payer_id = (await iam_service.identify_by_code(session, data.payer_identity_code)).id
        await ensure_not_seated(session, payer_id)

    now = clock.now()
    ts = TableSession(
        id=new_id(),
        store_id=current_store_id(),
        table_id=table.id,
        status=OPEN,
        locked_at=now,
        locked_by=actor.staff_id,
        initial_seat_count=data.seated_count,
        payer_user_id=payer_id,
        version=1,
    )
    session.add(ts)
    await flush_or_conflict(session)

    seats = [
        Seat(
            id=new_id(),
            store_id=ts.store_id,
            table_session_id=ts.id,
            seq_no=i,
            status=EMPTY,
            version=1,
        )
        for i in range(1, max(table.capacity, data.seated_count) + 1)
    ]
    seated = seats[: data.seated_count]
    for seat in seated:
        seat.status = ACTIVE
        seat.origin = LOCK
        seat.started_at = now
        seat.payer_user_id = payer_id
    if payer_id is not None:
        seated[0].user_id = payer_id
        seated[0].claimed_at = now
    session.add_all(seats)
    await flush_or_conflict(session)
    for seat in seated:
        add_seat_event(session, seat, EV_ADDED, actor, now, {"origin": LOCK})

    await events.publish(
        session,
        "TABLE_LOCKED",
        {
            "table_session_id": str(ts.id),
            "table_id": str(ts.table_id),
            "seat_ids": [str(s.id) for s in seated],
            "initial_seat_count": ts.initial_seat_count,
            "payer_user_id": str(payer_id) if payer_id else None,
            "links": [],
        },
        entity_refs=refs(ts),
        entity_key=entity_key(ts),
        actor=actor,
    )
    if payer_id is not None:
        await _claimed(session, ts, seated[0], actor, now)
    await session.flush()
    return session_out(ts, seats)


# ---------- 入桌（绑定座位） ----------


async def seat_added(
    session: AsyncSession, ts: TableSession, seat: Seat, actor: Principal, at: datetime
) -> None:
    """空座变为已入桌：席位时间线 + SEAT_ADDED。"""
    add_seat_event(
        session,
        seat,
        EV_ADDED,
        actor,
        at,
        {"origin": seat.origin, "started_at": str(seat.started_at)},
    )
    await events.publish(
        session,
        "SEAT_ADDED",
        {
            "seat_id": str(seat.id),
            "table_session_id": str(ts.id),
            "origin": seat.origin,
            "started_at": seat.started_at.isoformat() if seat.started_at else None,
            "payer_user_id": str(seat.payer_user_id) if seat.payer_user_id else None,
        },
        entity_refs={**refs(ts), "seat_id": str(seat.id)},
        entity_key=entity_key(ts),
        actor=actor,
    )


async def _claimed(
    session: AsyncSession, ts: TableSession, seat: Seat, actor: Principal, at: datetime
) -> None:
    add_seat_event(session, seat, EV_CLAIMED, actor, at, {"user_id": str(seat.user_id)})
    await events.publish(
        session,
        "SEAT_CLAIMED",
        {
            "seat_id": str(seat.id),
            "table_session_id": str(ts.id),
            "user_id": str(seat.user_id),
            "started_at": seat.started_at.isoformat() if seat.started_at else None,
        },
        entity_refs={**refs(ts), "seat_id": str(seat.id)},
        entity_key=entity_key(ts),
        actor=actor,
    )


async def bind_seat(
    session: AsyncSession,
    ts: TableSession,
    seat_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    actor: Principal,
) -> Seat:
    """把用户绑定到座位（R3，调用方已锁住 ts）。

    已入桌、未绑定的座位：继承开始时间；空座：变为已入桌（JOIN），从现在开始计时。
    """
    seat = await session.get(Seat, seat_id, with_for_update=True)
    if seat is None or seat.table_session_id != ts.id:
        raise NotFound("SES_SEAT_NOT_FOUND", "座位不存在，请刷新后重选")
    if seat.status not in (EMPTY, ACTIVE) or seat.user_id is not None:
        raise Conflict("SES_SEAT_TAKEN", f"{seat.seq_no} 号座位已有人，请重新选座")
    await ensure_not_seated(session, user_id)
    now = clock.now()
    was_empty = seat.status == EMPTY
    if was_empty:
        seat.status = ACTIVE
        seat.origin = JOIN
        seat.started_at = now
    seat.user_id = user_id
    seat.claimed_at = now
    seat.payer_user_id = user_id  # 已绑定的座位由本人付（S5 结账）
    seat.version += 1
    await flush_or_conflict(session)
    if was_empty:
        await seat_added(session, ts, seat, actor, now)
    await _claimed(session, ts, seat, actor, now)
    if ts.payer_user_id is None:
        # R10：没有指定付款人时，第一个入桌的用户成为付款人
        await set_payer(session, ts, user_id, actor=actor, at=now)
    else:
        ts.version += 1
    await session.flush()
    return seat


async def join(session: AsyncSession, data: JoinIn, *, principal: Principal) -> JoinOut:
    """顾客选座确认入桌（R2~R5、R7）：令牌 → 桌位 → OPEN 会话 → 绑定座位。"""
    if principal.user_id is None:
        raise Unauthorized("CORE_AUTH_REQUIRED", "请先登录")
    public = await str_service.resolve_tag(session, data.table_token)
    table = await str_service.get_table(session, public.id)
    check_in_service(table)
    ts = await open_session_of_table(session, table.id, lock=True)
    if ts is None:
        raise Conflict("SES_TABLE_NOT_LOCKED", f"{table.code} 还没有开台，请联系店员")
    seat = await bind_seat(session, ts, data.seat_id, principal.user_id, actor=principal)
    return JoinOut(
        table_session_id=ts.id,
        table_id=ts.table_id,
        seat=SeatOut.model_validate(seat),
        is_payer=ts.payer_user_id == principal.user_id,
        server_time=clock.now(),
    )


async def join_on_behalf(
    session: AsyncSession, session_id: uuid.UUID, data: JoinOnBehalfIn, *, actor: Principal
) -> SessionOut:
    """店员选座位、扫顾客身份码代入桌（SES-05）。座位不够时先加座位（T03）。"""
    ts = await load_session(session, session_id, lock=True)
    if ts.status != OPEN:
        raise Conflict("SES_SESSION_CLOSED", "桌位会话已结束，请刷新")
    user = await iam_service.identify_by_code(session, data.identity_code)
    await bind_seat(session, ts, data.seat_id, user.id, actor=actor)
    return session_out(ts, await seats_of(session, ts.id))
