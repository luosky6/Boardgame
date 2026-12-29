"""店员对玩家的操作：备注、移除、修正开始时间（R4、R21、R28、R35；S4 spec §4.2、§4.4、§4.5）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden
from app.plt.service import audit
from app.ses.models import (
    CLOSE_REMOVED,
    EV_NOTE_CHANGED,
    EV_REMOVED,
    EV_START_CORRECTED,
    REMOVED,
)
from app.ses.schemas import CorrectStartIn, NoteIn, RemoveIn, SessionOut
from app.ses.service.checkout import seat_segments
from app.ses.service.common import (
    add_seat_event,
    lock_sessions_of,
    publish,
    release_if_empty,
    require_active,
    session_out,
)
from app.str import service as str_service
from app.txn import service as txn


def _require_staff(actor: Principal) -> None:
    if actor.staff_id is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以操作")


async def set_note(
    session: AsyncSession, seat_id: uuid.UUID, data: NoteIn, *, actor: Principal
) -> SessionOut:
    """店员备注（帮助辨认访客，只在店员端显示）。记时间线，不进审计（S4 spec Q4）。"""
    _require_staff(actor)
    sessions, (seat,) = await lock_sessions_of(session, [seat_id])
    ts = sessions[seat.table_session_id]
    require_active(seat)
    note = data.note or None
    if note != seat.note:
        seat.note = note
        seat.version += 1
        await session.flush()
        add_seat_event(session, seat, EV_NOTE_CHANGED, actor, clock.now())
    return await session_out(session, ts)


async def remove_seats(
    session: AsyncSession, data: RemoveIn, *, actor: Principal
) -> list[SessionOut]:
    """移除登记错的玩家：REMOVED、不收费；会话空了自动释放（R4、R21）。返回涉及的会话。"""
    _require_staff(actor)
    sessions, seats = await lock_sessions_of(session, data.seat_ids)
    for seat in seats:
        require_active(seat)
        if await txn.has_pending_charges(session, seat.id):
            raise Conflict(
                "SES_SEAT_HAS_CHARGES", f"{seat.label} 还有未结账的点单，请先取消点单再移除"
            )
    now = clock.now()
    for seat in seats:
        seat.status = REMOVED
        seat.closed_at = now
        seat.close_type = CLOSE_REMOVED
        seat.version += 1
    await session.flush()
    for seat in seats:
        ts = sessions[seat.table_session_id]
        add_seat_event(session, seat, EV_REMOVED, actor, now, {"reason": data.reason})
        await publish(
            session,
            ts,
            "SEAT_REMOVED",
            {
                "seat_id": str(seat.id),
                "user_id": str(seat.user_id) if seat.user_id else None,
                "reason": data.reason,
            },
            actor=actor,
            extra_refs={"seat_id": str(seat.id)},
        )
        await audit.record(
            session,
            actor=actor,
            action="ses.seat.remove",
            target_type="seat",
            target_id=seat.id,
            before={"status": "ACTIVE", "label": seat.label},
            after={"status": REMOVED},
            reason=data.reason,
        )
    out = []
    for ts in sessions.values():
        ts.version += 1
        await release_if_empty(session, ts, actor=actor)
        out.append(await session_out(session, ts))
    return out


async def correct_start(
    session: AsyncSession, data: CorrectStartIn, *, actor: Principal
) -> list[SessionOut]:
    """修正开始时间（R28）：不早于本营业日开始、不晚于现在；只改计费中的玩家。"""
    _require_staff(actor)
    now = clock.now()
    lower = await str_service.business_day_start(session, now)
    new = data.started_at
    if new.tzinfo is None:
        raise AppError("SES_START_OUT_OF_RANGE", "时间必须带时区", status_code=400)
    if new > now or new < lower:
        raise AppError(
            "SES_START_OUT_OF_RANGE",
            "开始时间不能晚于现在，也不能早于本营业日开始",
            status_code=400,
            details={"min": lower.isoformat(), "max": now.isoformat()},
        )
    sessions, seats = await lock_sessions_of(session, data.seat_ids)
    for seat in seats:
        require_active(seat)
    old = {str(s.id): s.started_at.isoformat() for s in seats}
    for seat in seats:
        add_seat_event(
            session,
            seat,
            EV_START_CORRECTED,
            actor,
            now,
            {"old": seat.started_at.isoformat(), "new": new.isoformat(), "reason": data.reason},
        )
        seat.started_at = new
        seat.version += 1
    await session.flush()
    for seat in seats:
        tables = [s.table_id for s in await seat_segments(session, seat, now)]
        await txn.ensure_tables_priced(session, tables, started_at=new, seat=seat.label)
    by_session: dict[uuid.UUID, list[str]] = {}
    for seat in seats:
        by_session.setdefault(seat.table_session_id, []).append(str(seat.id))
    for sid, seat_ids in by_session.items():
        ts = sessions[sid]
        ts.version += 1
        await publish(
            session,
            ts,
            "SEAT_START_CORRECTED",
            {
                "seat_ids": seat_ids,
                "old_started_at": {k: old[k] for k in seat_ids},
                "new_started_at": new.isoformat(),
                "reason": data.reason,
            },
            actor=actor,
            source_type="STAFF_REPORTED",
        )
    await audit.record(
        session,
        actor=actor,
        action="ses.seat.correct_start",
        target_type="seat",
        target_id=seats[0].id,
        before=old,
        after={"started_at": new.isoformat(), "seat_ids": [str(s.id) for s in seats]},
        reason=data.reason,
    )
    return [await session_out(session, ts) for ts in sessions.values()]
