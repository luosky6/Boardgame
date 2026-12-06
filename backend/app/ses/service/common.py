"""SES 内部共用的小工具：加锁读取、时间线、错误翻译、访客编号、释放、输出组装。

并发：同一会话上的写操作先锁住 table_session 行，串行执行；
"一桌一个 OPEN 会话"、"一人一个计费中玩家"、"访客编号当天不重复"由数据库约束兜底。
"""

import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.plt.service import events
from app.ses.models import (
    ACTIVE,
    ALL_CLOSED,
    BILLING_STATUSES,
    OPEN,
    QUOTED,
    RELEASED,
    Seat,
    SeatEvent,
    TableSession,
)
from app.ses.schemas import SeatEventOut, SeatOut, SessionOut
from app.str import service as str_service
from app.str.service import TableOut

MAINTENANCE = "MAINTENANCE"

# 绑定前的额外检查（S5 由 TXN 注册"有欠款不能绑定"，R18）。返回不能绑定的原因，或 None。
BindCheck = Callable[[AsyncSession, uuid.UUID], Awaitable[str | None]]
_bind_checks: list[BindCheck] = []


def register_bind_check(check: BindCheck) -> None:
    if check not in _bind_checks:
        _bind_checks.append(check)


async def run_bind_checks(session: AsyncSession, user_id: uuid.UUID) -> None:
    for check in _bind_checks:
        problem = await check(session, user_id)
        if problem:
            raise Conflict("SES_BIND_BLOCKED", problem)


# ---------- 时间线与事件 ----------


def actor_of(p: Principal) -> tuple[str, uuid.UUID | None]:
    """玩家时间线里的操作人：店员记 staff_id，顾客记 user_id。"""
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


async def publish(
    session: AsyncSession,
    ts: TableSession,
    type_: str,
    payload: dict[str, Any],
    *,
    actor: Principal,
    source_type: str = "SYSTEM_FACT",
    extra_refs: dict[str, str] | None = None,
) -> None:
    await events.publish(
        session,
        type_,
        payload,
        entity_refs={**refs(ts), **(extra_refs or {})},
        entity_key=entity_key(ts),
        actor=actor,
        source_type=source_type,
    )


def ids(seats: Iterable[Seat]) -> list[str]:
    return [str(s.id) for s in seats]


# ---------- 数据库 ----------


async def flush_or_conflict(session: AsyncSession) -> None:
    """把唯一约束冲突翻译成业务错误（并发时的兜底）。"""
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:
        text = str(e.orig)
        if "uq_table_session_open_table" in text:
            raise Conflict("SES_TABLE_OCCUPIED", "这张桌刚被锁定，请刷新后重试") from e
        if "uq_seat_user_billing" in text:
            raise Conflict("SES_ALREADY_SEATED", "该用户已绑定了其他计费中的玩家") from e
        if "uq_seat_label" in text:
            raise Conflict("SES_LABEL_CONFLICT", "访客编号冲突，请重试") from e
        if "uq_seat_session_seq" in text:
            raise Conflict("SES_SEAT_CONFLICT", "玩家已变化，请刷新后重试") from e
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


async def load_seat(session: AsyncSession, seat_id: uuid.UUID) -> Seat:
    seat = await session.get(Seat, seat_id)
    if seat is None or seat.store_id != current_store_id():
        raise NotFound("SES_SEAT_NOT_FOUND", "玩家不存在，请刷新")
    return seat


async def lock_sessions_of(
    session: AsyncSession, seat_ids: Iterable[uuid.UUID]
) -> tuple[dict[uuid.UUID, TableSession], list[Seat]]:
    """按会话 ID 顺序锁住这些玩家所在的会话（避免死锁），再锁玩家行。"""
    wanted = list(dict.fromkeys(seat_ids))
    rows = (
        await session.execute(
            select(Seat.table_session_id).where(
                Seat.id.in_(wanted), Seat.store_id == current_store_id()
            )
        )
    ).all()
    sessions: dict[uuid.UUID, TableSession] = {}
    for sid in sorted({r[0] for r in rows}):
        sessions[sid] = await load_session(session, sid, lock=True)
    seats = list(
        (
            await session.execute(
                select(Seat).where(Seat.id.in_(wanted)).order_by(Seat.id).with_for_update()
            )
        ).scalars()
    )
    found = {s.id for s in seats}
    if len(found) != len(wanted):
        raise NotFound("SES_SEAT_NOT_FOUND", "玩家不存在，请刷新")
    by_id = {s.id: s for s in seats}
    return sessions, [by_id[i] for i in wanted]


async def seats_of(
    session: AsyncSession, session_id: uuid.UUID, *, active_only: bool = False
) -> list[Seat]:
    stmt = select(Seat).where(Seat.table_session_id == session_id)
    if active_only:
        stmt = stmt.where(Seat.status.in_(BILLING_STATUSES))
    return list((await session.execute(stmt.order_by(Seat.seq_no))).scalars())


async def active_count(session: AsyncSession, session_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(Seat)
            .where(Seat.table_session_id == session_id, Seat.status.in_(BILLING_STATUSES))
        )
        or 0
    )


async def next_seq_no(session: AsyncSession, session_id: uuid.UUID) -> int:
    current = await session.scalar(
        select(func.max(Seat.seq_no)).where(Seat.table_session_id == session_id)
    )
    return (current or 0) + 1


def require_active(seat: Seat) -> None:
    if seat.status == QUOTED:
        raise Conflict("SES_SEAT_NOT_ACTIVE", f"{seat.label} 正在结账中，请先取消结账")
    if seat.status != ACTIVE:
        raise Conflict("SES_SEAT_NOT_ACTIVE", f"{seat.label} 已经结束，不能再操作")


def check_in_service(table: TableOut) -> None:
    if table.service_status == MAINTENANCE:
        raise Conflict("SES_TABLE_IN_MAINTENANCE", f"{table.code} 停用中，不能使用")


async def ensure_not_seated(session: AsyncSession, user_id: uuid.UUID) -> None:
    """R5：一个用户同一时间只能绑定一个计费中的玩家。"""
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
        f"该顾客已在 {table.code} 计时中，不能同时绑定两个玩家",
        details={"table_id": str(table.id), "table_code": table.code},
    )


# ---------- 访客编号（R35） ----------


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def next_labels(
    session: AsyncSession, table: TableOut, count: int, at: datetime
) -> tuple[Any, list[str]]:
    """该桌当天接下来的 count 个访客编号：简称 + "-" + 两位流水号（满 99 用三位）。

    调用方已锁住该桌的 OPEN 会话（或刚新建），同一桌的编号生成是串行的；唯一约束兜底。
    """
    day = await str_service.business_day(session, at)
    prefix = table.short_code
    rows = await session.execute(
        select(Seat.label).where(
            Seat.store_id == current_store_id(),
            Seat.business_day == day,
            Seat.label.like(f"{_like_escape(prefix)}-%", escape="\\"),
        )
    )
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    used = [int(m.group(1)) for (label,) in rows if (m := pattern.match(label))]
    start = max(used, default=0) + 1
    return day, [f"{prefix}-{n:02d}" for n in range(start, start + count)]


# ---------- 释放（R19、R21、R24） ----------


async def release_if_empty(
    session: AsyncSession,
    ts: TableSession,
    *,
    reason: str = ALL_CLOSED,
    actor: Principal,
    moved_to_table_id: uuid.UUID | None = None,
) -> bool:
    """会话里没有计费中的玩家了就自动释放。调用方已锁住 ts。S5 结账关闭玩家时复用。

    整桌换桌移空时带上目标桌 `moved_to_table_id`，GAM 据此让在桌桌游随桌移动（S6 §4.2）。
    """
    if ts.status != OPEN or await active_count(session, ts.id) > 0:
        return False
    now = clock.now()
    ts.status = RELEASED
    ts.released_at = now
    ts.release_reason = reason
    ts.version += 1
    await session.flush()
    payload = {"table_session_id": str(ts.id), "table_id": str(ts.table_id), "reason": reason}
    if moved_to_table_id is not None:
        payload["moved_to_table_id"] = str(moved_to_table_id)
    await publish(session, ts, "TABLE_RELEASED", payload, actor=actor)
    return True


# ---------- 输出 ----------


async def seat_outs(session: AsyncSession, seats: list[Seat]) -> list[SeatOut]:
    out: list[SeatOut] = []
    for s in seats:
        item = SeatOut.model_validate(s)
        if s.user_id is not None:
            brief = await iam_service.get_user_brief(session, s.user_id)
            if brief is not None:
                item.nickname, item.user_code = brief.nickname, brief.code
        out.append(item)
    return out


async def session_out(
    session: AsyncSession, ts: TableSession, *, timeline: bool = False
) -> SessionOut:
    table = await str_service.get_table(session, ts.table_id)
    seats = await seats_of(session, ts.id)
    active = sum(1 for s in seats if s.status in BILLING_STATUSES)
    events_out: list[SeatEventOut] = []
    if timeline:
        rows = await session.execute(
            select(SeatEvent)
            .where(SeatEvent.table_session_id == ts.id)
            .order_by(SeatEvent.occurred_at, SeatEvent.id)
        )
        events_out = [SeatEventOut.model_validate(e) for e in rows.scalars()]
    return SessionOut(
        id=ts.id,
        table_id=ts.table_id,
        table_code=table.code,
        capacity=table.capacity,
        status=ts.status,  # type: ignore[arg-type]
        locked_at=ts.locked_at,
        released_at=ts.released_at,
        release_reason=ts.release_reason,
        seats=await seat_outs(session, seats),
        active_count=active,
        over_capacity=active > table.capacity,
        timeline=events_out,
        server_time=clock.now(),
    )
