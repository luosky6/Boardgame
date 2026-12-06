"""交接班（OPS-05，S8b spec §4）：不排班、不打卡，只有"交班 → 确认接班"。

- 交班时把未完成工单、打开中的异常、今天没勾完的清单项快照进 summary。
- 全店同时只有一条待接班（部分唯一索引兜底）。
- 接班时，交班人负责的处理中工单转给接班人（TICKET_CLAIMED，by = HANDOVER）。
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.ops.models import (
    HO_ACKNOWLEDGED,
    HO_CANCELLED,
    HO_PENDING,
    IN_PROGRESS,
    TICKET_ACTIVE,
    ServiceTicket,
    ShiftHandover,
)
from app.ops.schemas import (
    HandoverChecklistGap,
    HandoverException,
    HandoverIn,
    HandoverOut,
    HandoverSummary,
    HandoverTicket,
)
from app.ops.service import checklists, exceptions, tickets
from app.plt.service import events

RECENT_DAYS = 7


async def preview(session: AsyncSession) -> HandoverSummary:
    rows = list(
        await session.scalars(
            select(ServiceTicket)
            .where(
                ServiceTicket.store_id == current_store_id(),
                ServiceTicket.status.in_(TICKET_ACTIVE),
            )
            .order_by(ServiceTicket.created_at)
        )
    )
    outs = await tickets.outs(session, rows)
    excs = await exceptions.list_exceptions(session, "open")
    gaps = await checklists.gaps(session)
    return HandoverSummary(
        tickets=[
            HandoverTicket(
                id=t.id,
                type=t.type,
                status=t.status,
                table_code=t.table_code,
                assignee_name=t.assignee_name,
            )
            for t in outs
        ],
        exceptions=[
            HandoverException(
                id=e.id, type=e.type, table_code=e.table_code, amount_fen=e.amount_fen
            )
            for e in excs
        ],
        checklist=[HandoverChecklistGap(template_name=n, text=t) for n, t in gaps],
    )


async def _outs(
    session: AsyncSession, rows: list[ShiftHandover], viewer: Principal
) -> list[HandoverOut]:
    ids = {r.from_staff_id for r in rows} | {r.to_staff_id for r in rows if r.to_staff_id}
    names = await iam.staff_names(session, list(ids))
    return [
        HandoverOut(
            id=r.id,
            status=r.status,  # type: ignore[arg-type]
            from_staff_id=r.from_staff_id,
            from_name=names.get(r.from_staff_id, "店员"),
            to_staff_id=r.to_staff_id,
            to_name=names.get(r.to_staff_id) if r.to_staff_id else None,
            note=r.note,
            summary=HandoverSummary.model_validate(r.summary),
            created_at=r.created_at,
            closed_at=r.closed_at,
            mine=r.from_staff_id == viewer.staff_id,
        )
        for r in rows
    ]


async def list_handovers(session: AsyncSession, *, viewer: Principal) -> list[HandoverOut]:
    """待接班的在最前，然后是最近 7 天的记录（新的在前）。"""
    since = clock.now() - timedelta(days=RECENT_DAYS)
    rows = list(
        await session.scalars(
            select(ShiftHandover)
            .where(
                ShiftHandover.store_id == current_store_id(),
                or_(ShiftHandover.status == HO_PENDING, ShiftHandover.created_at >= since),
            )
            .order_by(ShiftHandover.created_at.desc())
        )
    )
    rows.sort(key=lambda r: r.status != HO_PENDING)
    return await _outs(session, rows, viewer)


async def _publish(
    session: AsyncSession, r: ShiftHandover, type_: str, actor: Principal, **extra: object
) -> None:
    await events.publish(
        session,
        type_,
        {
            "handover_id": str(r.id),
            "from_staff_id": str(r.from_staff_id),
            "to_staff_id": str(r.to_staff_id) if r.to_staff_id else None,
            **extra,
        },
        entity_refs={"handover_id": str(r.id)},
        entity_key=f"handover:{r.id}",
        actor=actor,
    )


async def create(session: AsyncSession, data: HandoverIn, *, actor: Principal) -> HandoverOut:
    assert actor.staff_id
    summary = await preview(session)
    r = ShiftHandover(
        id=new_id(),
        store_id=current_store_id(),
        status=HO_PENDING,
        from_staff_id=actor.staff_id,
        note=data.note or None,
        summary=summary.model_dump(mode="json"),
        created_at=clock.now(),
    )
    try:
        async with session.begin_nested():
            session.add(r)
            await session.flush()
    except IntegrityError:
        raise Conflict("OPS_HANDOVER_PENDING", "已有一条待接班的交班，请先接班或撤回") from None
    await _publish(
        session,
        r,
        "HANDOVER_CREATED",
        actor,
        tickets=len(summary.tickets),
        exceptions=len(summary.exceptions),
        checklist=len(summary.checklist),
    )
    return (await _outs(session, [r], actor))[0]


async def _load(session: AsyncSession, hid: uuid.UUID) -> ShiftHandover:
    r = await session.get(ShiftHandover, hid, with_for_update=True)
    if r is None or r.store_id != current_store_id():
        raise NotFound("OPS_HANDOVER_NOT_FOUND", "交班记录不存在")
    if r.status != HO_PENDING:
        raise Conflict("OPS_HANDOVER_STATE", "这次交班已接班或已撤回")
    return r


async def acknowledge(session: AsyncSession, hid: uuid.UUID, *, actor: Principal) -> HandoverOut:
    r = await _load(session, hid)
    if r.from_staff_id == actor.staff_id:
        raise Conflict("OPS_HANDOVER_SELF", "不能自己接自己的班")
    r.status = HO_ACKNOWLEDGED
    r.to_staff_id = actor.staff_id
    r.closed_at = clock.now()
    # 交班人手上的处理中工单转给接班人
    moved = list(
        await session.scalars(
            select(ServiceTicket)
            .where(
                ServiceTicket.store_id == r.store_id,
                ServiceTicket.status == IN_PROGRESS,
                ServiceTicket.assignee_staff_id == r.from_staff_id,
            )
            .with_for_update()
        )
    )
    for t in moved:
        t.assignee_staff_id = actor.staff_id
        t.version += 1
    await session.flush()
    for t in moved:
        await tickets.publish(session, t, "TICKET_CLAIMED", actor, by="HANDOVER")
    await _publish(session, r, "HANDOVER_ACKNOWLEDGED", actor, moved_tickets=len(moved))
    return (await _outs(session, [r], actor))[0]


async def cancel(session: AsyncSession, hid: uuid.UUID, *, actor: Principal) -> HandoverOut:
    r = await _load(session, hid)
    if r.from_staff_id != actor.staff_id:
        raise Forbidden("OPS_NOT_HANDOVER_OWNER", "只有交班人能撤回")
    r.status = HO_CANCELLED
    r.closed_at = clock.now()
    await session.flush()
    await _publish(session, r, "HANDOVER_CANCELLED", actor)
    return (await _outs(session, [r], actor))[0]


async def counts_by_staff(
    session: AsyncSession, start: datetime, end: datetime
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """区间内（UTC 时刻）每位员工交班、接班次数（已接班的才算），工作记录用。"""
    rows = list(
        await session.scalars(
            select(ShiftHandover).where(
                ShiftHandover.store_id == current_store_id(),
                ShiftHandover.status == HO_ACKNOWLEDGED,
                ShiftHandover.created_at >= start,
                ShiftHandover.created_at < end,
            )
        )
    )
    given: dict[uuid.UUID, int] = {}
    taken: dict[uuid.UUID, int] = {}
    for r in rows:
        given[r.from_staff_id] = given.get(r.from_staff_id, 0) + 1
        if r.to_staff_id:
            taken[r.to_staff_id] = taken.get(r.to_staff_id, 0) + 1
    return given, taken
