"""异常中心（OPS-09，S8a spec §4）：事件打开 / 自动关闭，打烊检查，店员手工关闭。

同一对象同一类型打开中的异常只有一条（部分唯一索引）；重复事件幂等。
超时未结账每个桌位会话最多打开一次（手工关闭后不会再被定时任务打开）。
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.ops.models import DISMISSED, EXC_OPEN, RESOLVED, ExceptionCase
from app.ops.schemas import ExceptionOut
from app.ops.service.settings import SYSTEM, get_settings
from app.plt.service import audit, events
from app.ses import service as ses
from app.str import service as str_service

RECENT_DAYS = 7
OVERTIME = "OVERTIME_SEAT"


async def outs(session: AsyncSession, rows: list[ExceptionCase]) -> list[ExceptionOut]:
    if not rows:
        return []
    tables = {t.id: t.code for t in await str_service.list_tables(session)}
    names = await iam.staff_names(
        session, list({r.closed_by_staff_id for r in rows if r.closed_by_staff_id})
    )
    return [
        ExceptionOut(
            id=r.id,
            type=r.type,  # type: ignore[arg-type]
            status=r.status,  # type: ignore[arg-type]
            ref_type=r.ref_type,
            ref_id=r.ref_id,
            table_id=r.table_id,
            table_code=tables.get(r.table_id) if r.table_id else None,
            amount_fen=r.amount_fen,
            detail=r.detail,
            opened_at=r.opened_at,
            closed_at=r.closed_at,
            close_reason=r.close_reason,
            closed_by_name=names.get(r.closed_by_staff_id) if r.closed_by_staff_id else None,
        )
        for r in rows
    ]


async def list_exceptions(session: AsyncSession, view: str) -> list[ExceptionOut]:
    stmt = select(ExceptionCase).where(ExceptionCase.store_id == current_store_id())
    if view == "open":
        stmt = stmt.where(ExceptionCase.status == EXC_OPEN)
    else:
        since = clock.now() - timedelta(days=RECENT_DAYS)
        stmt = stmt.where(ExceptionCase.status != EXC_OPEN, ExceptionCase.closed_at >= since)
    rows = await session.scalars(stmt.order_by(ExceptionCase.opened_at.desc()).limit(200))
    return await outs(session, list(rows))


async def open_count(session: AsyncSession) -> int:
    return len(await list_exceptions(session, "open"))


async def _publish(session: AsyncSession, r: ExceptionCase, type_: str, actor: Principal) -> None:
    tables = {t.id: t.code for t in await str_service.list_tables(session)} if r.table_id else {}
    await events.publish(
        session,
        type_,
        {
            "case_id": str(r.id),
            "type": r.type,
            "ref_type": r.ref_type,
            "ref_id": str(r.ref_id),
            "table_id": str(r.table_id) if r.table_id else None,
            "table_code": tables.get(r.table_id) if r.table_id else None,
            "status": r.status,
        },
        entity_refs={"case_id": str(r.id)},
        entity_key=f"exception:{r.id}",
        actor=actor,
    )


async def raise_case(
    session: AsyncSession,
    type_: str,
    ref_type: str,
    ref_id: uuid.UUID,
    *,
    table_id: uuid.UUID | None = None,
    amount_fen: int | None = None,
    detail: dict[str, Any] | None = None,
) -> ExceptionCase | None:
    """打开异常；已有打开中的同类异常时不重复打开，返回 None。"""
    existing = await _find(session, type_, ref_type, ref_id)
    if existing is not None:
        return None
    r = ExceptionCase(
        id=new_id(),
        store_id=current_store_id(),
        type=type_,
        status=EXC_OPEN,
        ref_type=ref_type,
        ref_id=ref_id,
        table_id=table_id,
        amount_fen=amount_fen,
        detail=detail or {},
        opened_at=clock.now(),
    )
    try:
        async with session.begin_nested():
            session.add(r)
            await session.flush()
    except IntegrityError:
        return None
    await _publish(session, r, "EXCEPTION_RAISED", SYSTEM)
    return r


async def _find(
    session: AsyncSession, type_: str, ref_type: str, ref_id: uuid.UUID, *, any_status: bool = False
) -> ExceptionCase | None:
    stmt = select(ExceptionCase).where(
        ExceptionCase.type == type_,
        ExceptionCase.ref_type == ref_type,
        ExceptionCase.ref_id == ref_id,
    )
    if not any_status:
        stmt = stmt.where(ExceptionCase.status == EXC_OPEN)
    return (await session.execute(stmt.with_for_update().limit(1))).scalar_one_or_none()


async def resolve(session: AsyncSession, type_: str, ref_type: str, ref_id: uuid.UUID) -> bool:
    r = await _find(session, type_, ref_type, ref_id)
    if r is None:
        return False
    r.status, r.closed_at = RESOLVED, clock.now()
    await session.flush()
    await _publish(session, r, "EXCEPTION_RESOLVED", SYSTEM)
    return True


async def dismiss(
    session: AsyncSession, case_id: uuid.UUID, reason: str, *, actor: Principal
) -> ExceptionOut:
    r = (
        await session.execute(
            select(ExceptionCase)
            .where(ExceptionCase.id == case_id, ExceptionCase.store_id == current_store_id())
            .with_for_update()
        )
    ).scalar_one_or_none()
    if r is None:
        raise NotFound("OPS_EXCEPTION_NOT_FOUND", "异常不存在")
    if r.status != EXC_OPEN:
        raise Conflict("OPS_EXCEPTION_CLOSED", "这条异常已经关闭")
    r.status, r.closed_at = DISMISSED, clock.now()
    r.close_reason, r.closed_by_staff_id = reason, actor.staff_id
    await session.flush()
    await _publish(session, r, "EXCEPTION_RESOLVED", actor)
    await audit.record(
        session,
        actor=actor,
        action="ops.exception.dismiss",
        target_type="exception",
        target_id=r.id,
        reason=reason,
        before={"status": EXC_OPEN, "type": r.type},
        after={"status": DISMISSED},
    )
    return (await outs(session, [r]))[0]


# ---------- 超时未结账 ----------


async def check_overtime(session: AsyncSession) -> int:
    """定时任务：打烊后仍有计费中玩家的桌位会话；可选计时超过 overtime_hours。"""
    now = clock.now()
    s = await get_settings(session)
    day = await str_service.business_day(session, now)
    hours = await str_service.business_hours_on(session, day)
    closed = hours is not None and now >= hours[1]
    n = 0
    for b in await ses.billing_sessions(session):
        reason = None
        if closed:
            reason = "CLOSE"
        elif s.overtime_hours and now - b.earliest_started_at >= timedelta(hours=s.overtime_hours):
            reason = "HOURS"
        if reason is None:
            continue
        if await _find(session, OVERTIME, "TABLE_SESSION", b.table_session_id, any_status=True):
            continue
        made = await raise_case(
            session,
            OVERTIME,
            "TABLE_SESSION",
            b.table_session_id,
            table_id=b.table_id,
            detail={"reason": reason, "seats": b.seats, "business_day": day.isoformat()},
        )
        n += made is not None
    return n


async def on_seats_left(session: AsyncSession, table_session_id: uuid.UUID) -> None:
    """玩家关闭、移除、换走或桌位释放后：会话里没有计费中玩家就关闭超时异常。"""
    if await ses.billing_count(session, table_session_id) == 0:
        await resolve(session, OVERTIME, "TABLE_SESSION", table_session_id)
