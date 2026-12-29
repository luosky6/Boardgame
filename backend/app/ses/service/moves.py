"""换桌、合桌、拆桌（R22~R24、SES-09；S4 spec §4.6）。

三种操作都是"把若干玩家移到目标桌的会话"：目标桌有 OPEN 会话就并入，空闲就自动锁桌。
每个玩家保留开始时间、绑定、访客编号和备注；原会话被移空时自动释放（MOVED_OUT）。
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.ses.models import EV_MOVED_IN, EV_MOVED_OUT, MOVED_OUT, OPEN, Seat, TableSession
from app.ses.schemas import MoveIn, MoveOut
from app.ses.service.common import (
    add_seat_event,
    check_in_service,
    flush_or_conflict,
    load_session,
    next_seq_no,
    open_session_of_table,
    publish,
    release_if_empty,
    require_active,
    session_out,
)
from app.str import service as str_service
from app.txn import service as txn


async def move_seats(session: AsyncSession, data: MoveIn, *, actor: Principal) -> MoveOut:
    if actor.staff_id is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以换桌")
    table = await str_service.hold_table(session, data.target_table_id)
    check_in_service(table)
    wanted = list(dict.fromkeys(data.seat_ids))

    # 按会话 ID 顺序加锁（原会话 + 目标会话），避免两个店员交叉移动时死锁
    source_ids = {
        r[0]
        for r in (
            await session.execute(
                select(Seat.table_session_id).where(
                    Seat.id.in_(wanted), Seat.store_id == current_store_id()
                )
            )
        ).all()
    }
    target = await open_session_of_table(session, table.id)
    lock_ids = sorted(source_ids | ({target.id} if target else set()))
    locked: dict[uuid.UUID, TableSession] = {}
    for sid in lock_ids:
        locked[sid] = await load_session(session, sid, lock=True)
    seats = list(
        (
            await session.execute(
                select(Seat).where(Seat.id.in_(wanted)).order_by(Seat.id).with_for_update()
            )
        ).scalars()
    )
    if len(seats) != len(wanted):
        raise NotFound("SES_SEAT_NOT_FOUND", "玩家不存在，请刷新")
    order = {sid: i for i, sid in enumerate(wanted)}
    seats.sort(key=lambda s: order[s.id])
    for seat in seats:
        require_active(seat)
        if locked[seat.table_session_id].status != OPEN:
            raise AppError("SES_SESSION_CLOSED", "桌位会话已结束，请刷新", status_code=409)
    target = locked.get(target.id) if target else None
    moving = [s for s in seats if target is None or s.table_session_id != target.id]
    if not moving:
        raise AppError("SES_MOVE_SAME_TABLE", f"这些玩家已经在 {table.code}", status_code=400)

    for seat in moving:
        await txn.ensure_tables_priced(
            session, [table.id], started_at=seat.started_at, seat=seat.label
        )

    now = clock.now()
    newly_locked = target is None
    if target is None:
        if not actor.has("ses.table.lock"):
            raise Forbidden("CORE_PERMISSION_DENIED", "目标桌空闲，需要锁桌权限（ses.table.lock）")
        target = TableSession(
            id=new_id(),
            store_id=current_store_id(),
            table_id=table.id,
            status=OPEN,
            locked_at=now,
            locked_by=actor.staff_id,
            version=1,
        )
        session.add(target)
        await flush_or_conflict(session)

    seq = await next_seq_no(session, target.id)
    moved_from: dict[uuid.UUID, list[Seat]] = {}
    for seat in moving:
        source = seat.table_session_id
        moved_from.setdefault(source, []).append(seat)
        add_seat_event(session, seat, EV_MOVED_OUT, actor, now, {"to_session_id": str(target.id)})
        seat.table_session_id = target.id
        seat.seq_no = seq
        seq += 1
        seat.version += 1
        await flush_or_conflict(session)
        add_seat_event(session, seat, EV_MOVED_IN, actor, now, {"from_session_id": str(source)})
    target.version += 1
    await session.flush()

    if newly_locked:
        await publish(
            session,
            target,
            "TABLE_LOCKED",
            {
                "table_session_id": str(target.id),
                "table_id": str(target.table_id),
                "seat_ids": [str(s.id) for s in moving],
                "links": [],
            },
            actor=actor,
        )
    released: list[uuid.UUID] = []
    for source_id, group in moved_from.items():
        source = locked[source_id]
        source.version += 1
        await publish(
            session,
            source,
            "SEATS_MOVED",
            {
                "seat_ids": [str(s.id) for s in group],
                "from_session_id": str(source_id),
                "to_session_id": str(target.id),
                "to_table_id": str(target.table_id),
            },
            actor=actor,
            extra_refs={"to_session_id": str(target.id)},
        )
        if await release_if_empty(
            session, source, reason=MOVED_OUT, actor=actor, moved_to_table_id=target.table_id
        ):
            released.append(source_id)
    return MoveOut(target=await session_out(session, target), released_session_ids=released)
