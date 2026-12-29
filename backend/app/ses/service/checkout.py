"""结账、代结账转欠款、登记坏账（SES-07、SES-08；S5a spec §4.3、§4.6、§4.7）。

- 计费分段来自玩家时间线：ADDED（初始桌）+ 每次 MOVED_IN（换桌时刻、新桌）。金额由 TXN 计算。
- 加锁顺序：结账单 → 桌位会话（按 ID）→ 玩家，与 S4 的操作一致，避免死锁。
- 付清由 TXN 发布 ORDER_PAID，SES 订阅后关闭玩家（异步，订阅者幂等）。
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.plt.service import audit
from app.ses.models import (
    ACTIVE,
    CHECKOUT_CANCELLED,
    CHECKOUT_COMPLETED,
    CHECKOUT_OPEN,
    CLOSE_DEBT,
    CLOSE_PAID,
    CLOSE_WRITTEN_OFF,
    CLOSED,
    CLOSED_WITH_DEBT,
    EV_ADDED,
    EV_CLOSED,
    EV_MOVED_IN,
    EV_QUOTE_CANCELLED,
    EV_QUOTED,
    QUOTED,
    WRITTEN_OFF,
    Checkout,
    CheckoutSeat,
    Seat,
    SeatEvent,
    TableSession,
)
from app.ses.schemas import (
    CheckoutBrief,
    CheckoutIn,
    CheckoutOut,
    CheckoutSeatOut,
    CloseSeatsIn,
    SessionOut,
)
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

SYSTEM = Principal(actor_type="SYSTEM", actor_id="ses.checkout")


def _require_staff(actor: Principal) -> None:
    if actor.staff_id is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以操作")


def _check_end(seat: Seat, end: datetime, now: datetime) -> None:
    if end.tzinfo is None:
        raise AppError("SES_END_OUT_OF_RANGE", "时间必须带时区", status_code=400)
    if end < seat.started_at or end > now:
        raise AppError(
            "SES_END_OUT_OF_RANGE",
            f"{seat.label} 的离开时间不能早于开始时间，也不能晚于现在",
            status_code=400,
            details={"min": seat.started_at.isoformat(), "max": now.isoformat()},
        )


async def seat_segments(
    session: AsyncSession, seat: Seat, end: datetime
) -> tuple[txn.SeatSegment, ...]:
    """玩家的计费分段：[(桌位, 起, 止)]，按换桌时刻切开（R23 计时不中断）。"""
    rows = list(
        (
            await session.execute(
                select(SeatEvent)
                .where(SeatEvent.seat_id == seat.id, SeatEvent.type.in_((EV_ADDED, EV_MOVED_IN)))
                .order_by(SeatEvent.occurred_at, SeatEvent.id)
            )
        ).scalars()
    )
    tables: dict[uuid.UUID, uuid.UUID] = {}

    async def table_of(session_id: uuid.UUID) -> uuid.UUID:
        if session_id not in tables:
            ts = await session.get(TableSession, session_id)
            assert ts is not None
            tables[session_id] = ts.table_id
        return tables[session_id]

    points: list[tuple[datetime, uuid.UUID]] = []
    for e in rows:
        at = seat.started_at if e.type == EV_ADDED else max(e.occurred_at, seat.started_at)
        points.append((at, await table_of(e.table_session_id)))
    if not points:  # 兜底：没有时间线时按当前桌
        points.append((seat.started_at, await table_of(seat.table_session_id)))
    points[0] = (seat.started_at, points[0][1])
    segs: list[txn.SeatSegment] = []
    for i, (start, table_id) in enumerate(points):
        stop = points[i + 1][0] if i + 1 < len(points) else end
        stop = min(stop, end)
        if stop > start or (not segs and i == len(points) - 1):
            segs.append(txn.SeatSegment(table_id, start, max(stop, start)))
    if not segs:
        segs.append(txn.SeatSegment(points[0][1], seat.started_at, end))
    return tuple(segs)


async def _items(
    session: AsyncSession, seats: list[Seat], ends: dict[uuid.UUID, datetime]
) -> list[txn.SeatQuoteItem]:
    return [
        txn.SeatQuoteItem(
            seat_id=s.id,
            label=s.label,
            user_id=s.user_id,
            segments=await seat_segments(session, s, ends[s.id]),
        )
        for s in seats
    ]


# ---------- 结账单 ----------


async def _load_checkout(
    session: AsyncSession, checkout_id: uuid.UUID, *, lock: bool = False
) -> Checkout:
    row = await session.get(Checkout, checkout_id, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("SES_CHECKOUT_NOT_FOUND", "结账单不存在")
    return row


async def _checkout_seats(session: AsyncSession, checkout_id: uuid.UUID) -> list[CheckoutSeat]:
    return list(
        (
            await session.execute(
                select(CheckoutSeat)
                .where(CheckoutSeat.checkout_id == checkout_id)
                .order_by(CheckoutSeat.id)
            )
        ).scalars()
    )


async def checkout_out(session: AsyncSession, co: Checkout) -> CheckoutOut:
    rows = await _checkout_seats(session, co.id)
    seats_out = []
    for cs in rows:
        seat = await session.get(Seat, cs.seat_id)
        assert seat is not None
        ts = await session.get(TableSession, seat.table_session_id)
        assert ts is not None
        table = await str_service.get_table(session, ts.table_id)
        seats_out.append(
            CheckoutSeatOut(
                seat_id=seat.id,
                label=seat.label,
                table_code=table.code,
                status=seat.status,  # type: ignore[arg-type]
                started_at=seat.started_at,
                billing_end_at=seat.billing_end_at,
                end_override_at=cs.end_override_at,
                end_reason=cs.end_reason,
            )
        )
    return CheckoutOut(
        id=co.id,
        status=co.status,  # type: ignore[arg-type]
        requested_at=co.requested_at,
        completed_at=co.completed_at,
        payer_user_id=co.payer_user_id,
        cancelled_at=co.cancelled_at,
        seats=seats_out,
        order=await txn.get_order(session, co.order_id),
        server_time=clock.now(),
    )


async def get_checkout(session: AsyncSession, checkout_id: uuid.UUID) -> CheckoutOut:
    return await checkout_out(session, await _load_checkout(session, checkout_id))


async def list_open_checkouts(session: AsyncSession) -> list[CheckoutBrief]:
    rows = (
        await session.execute(
            select(Checkout)
            .where(Checkout.store_id == current_store_id(), Checkout.status == CHECKOUT_OPEN)
            .order_by(Checkout.requested_at)
        )
    ).scalars()
    out = []
    for co in rows:
        order = await txn.get_order(session, co.order_id)
        labels = [
            seat.label
            for cs in await _checkout_seats(session, co.id)
            if (seat := await session.get(Seat, cs.seat_id)) is not None
        ]
        out.append(
            CheckoutBrief(
                id=co.id,
                status=co.status,
                requested_at=co.requested_at,
                labels=labels,
                order_code=order.code,
                total_fen=order.total_fen,
                paid_fen=order.paid_fen,
                expired=order.expired,
            )
        )
    return out


async def start_checkout(
    session: AsyncSession, data: CheckoutIn, *, actor: Principal
) -> CheckoutOut:
    """发起结账（R12、R15、R16）：玩家 QUOTED，生成结账单和报价订单。"""
    _require_staff(actor)
    wanted = list(dict.fromkeys(data.seat_ids))
    overrides = {o.seat_id: o for o in data.end_overrides}
    if not set(overrides) <= set(wanted):
        raise AppError("SES_END_OUT_OF_RANGE", "离开时间只能填给选中的玩家", status_code=400)
    # 会员码先于会话加锁，和绑定、登记的顺序一致（S45）
    payer = (
        (await iam_service.consume_code(session, data.payer_text)).id if data.payer_text else None
    )
    sessions, seats = await lock_sessions_of(session, wanted)
    for seat in seats:
        require_active(seat)
    now = clock.now()
    ends: dict[uuid.UUID, datetime] = {}
    for seat in seats:
        o = overrides.get(seat.id)
        if o is not None:
            _check_end(seat, o.ended_at, now)
        ends[seat.id] = o.ended_at if o is not None else now
    co = Checkout(
        id=new_id(),
        store_id=current_store_id(),
        status=CHECKOUT_OPEN,
        initiated_by=actor.staff_id,
        payer_user_id=payer,
        requested_at=now,
        version=1,
    )
    order = await txn.quote(
        session,
        checkout_id=co.id,
        items=await _items(session, seats, ends),
        actor=actor,
        payer_user_id=payer,
    )
    co.order_id = order.id
    session.add(co)
    await session.flush()
    for seat in seats:
        o = overrides.get(seat.id)
        session.add(
            CheckoutSeat(
                id=new_id(),
                checkout_id=co.id,
                seat_id=seat.id,
                end_override_at=o.ended_at if o else None,
                end_reason=o.reason if o else None,
                active=True,
            )
        )
        seat.status = QUOTED
        seat.billing_end_at = ends[seat.id]
        seat.version += 1
    await session.flush()
    for seat in seats:
        add_seat_event(
            session,
            seat,
            EV_QUOTED,
            actor,
            now,
            {"checkout_id": str(co.id), "billing_end_at": ends[seat.id].isoformat()},
        )
        o = overrides.get(seat.id)
        if o is not None:
            await audit.record(
                session,
                actor=actor,
                action="ses.checkout.end_override",
                target_type="seat",
                target_id=seat.id,
                before={"billing_end_at": now.isoformat()},
                after={"billing_end_at": o.ended_at.isoformat(), "checkout_id": str(co.id)},
                reason=o.reason,
            )
    await _publish_by_session(
        session,
        sessions,
        seats,
        "CHECKOUT_REQUESTED",
        {"checkout_id": str(co.id), "order_id": str(order.id), "total_fen": order.total_fen},
        actor=actor,
    )
    return await checkout_out(session, co)


async def _publish_by_session(
    session: AsyncSession,
    sessions: dict[uuid.UUID, TableSession],
    seats: list[Seat],
    type_: str,
    payload: dict[str, object],
    *,
    actor: Principal,
) -> None:
    groups: dict[uuid.UUID, list[str]] = {}
    for s in seats:
        groups.setdefault(s.table_session_id, []).append(str(s.id))
    for sid, seat_ids in groups.items():
        ts = sessions[sid]
        ts.version += 1
        await publish(session, ts, type_, {**payload, "seat_ids": seat_ids}, actor=actor)


async def _lock_checkout_seats(
    session: AsyncSession, co: Checkout
) -> tuple[list[CheckoutSeat], dict[uuid.UUID, TableSession], list[Seat]]:
    rows = [cs for cs in await _checkout_seats(session, co.id) if cs.active]
    sessions, seats = await lock_sessions_of(session, [cs.seat_id for cs in rows])
    return rows, sessions, seats


async def _void(
    session: AsyncSession, order_id: uuid.UUID, *, actor: Principal, reason: str
) -> None:
    try:
        await txn.void_order(session, order_id, actor=actor, reason=reason)
    except AppError as e:
        if e.code == "TXN_ORDER_HAS_PAYMENT":
            raise Conflict(
                "SES_CHECKOUT_HAS_PAYMENT", "已有付款或顾客正在支付，不能取消；请收齐或改价免单"
            ) from e
        raise


async def cancel_checkout(
    session: AsyncSession, checkout_id: uuid.UUID, *, actor: Principal
) -> CheckoutOut:
    """取消结账（R14）：报价作废，玩家回到计时中，开始时间不变。"""
    _require_staff(actor)
    co = await _load_checkout(session, checkout_id, lock=True)
    if co.status != CHECKOUT_OPEN:
        raise Conflict("SES_CHECKOUT_CLOSED", "结账单已结束，请刷新")
    rows, sessions, seats = await _lock_checkout_seats(session, co)
    await _void(session, co.order_id, actor=actor, reason="取消结账")
    now = clock.now()
    for cs in rows:
        cs.active = False
    for seat in seats:
        seat.status = ACTIVE
        seat.billing_end_at = None
        seat.version += 1
    co.status = CHECKOUT_CANCELLED
    co.cancelled_at = now
    co.version += 1
    await session.flush()
    for seat in seats:
        add_seat_event(session, seat, EV_QUOTE_CANCELLED, actor, now, {"checkout_id": str(co.id)})
    await _publish_by_session(
        session, sessions, seats, "CHECKOUT_CANCELLED", {"checkout_id": str(co.id)}, actor=actor
    )
    return await checkout_out(session, co)


async def renew_quote(
    session: AsyncSession, checkout_id: uuid.UUID, *, actor: Principal
) -> CheckoutOut:
    """重新报价（R13）：旧订单作废，按此刻重新计费；填了实际离开时间的玩家不变。"""
    _require_staff(actor)
    co = await _load_checkout(session, checkout_id, lock=True)
    if co.status != CHECKOUT_OPEN:
        raise Conflict("SES_CHECKOUT_CLOSED", "结账单已结束，请刷新")
    rows, sessions, seats = await _lock_checkout_seats(session, co)
    await _void(session, co.order_id, actor=actor, reason="重新报价")
    now = clock.now()
    overrides = {cs.seat_id: cs.end_override_at for cs in rows}
    ends = {s.id: overrides.get(s.id) or now for s in seats}
    old_order = co.order_id
    order = await txn.quote(
        session,
        checkout_id=co.id,
        items=await _items(session, seats, ends),
        actor=actor,
        payer_user_id=co.payer_user_id,
    )
    co.order_id = order.id
    co.version += 1
    for seat in seats:
        seat.billing_end_at = ends[seat.id]
        seat.version += 1
    await session.flush()
    await _publish_by_session(
        session,
        sessions,
        seats,
        "QUOTE_RENEWED",
        {
            "checkout_id": str(co.id),
            "old_order_id": str(old_order),
            "order_id": str(order.id),
            "total_fen": order.total_fen,
        },
        actor=actor,
    )
    return await checkout_out(session, co)


async def complete_paid(session: AsyncSession, checkout_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """ORDER_PAID 的订阅者调用：玩家 CLOSED，结账单 COMPLETED，桌位空了就释放。幂等。"""
    co = await session.get(Checkout, checkout_id, with_for_update=True)
    if co is None or co.status != CHECKOUT_OPEN or co.order_id != order_id:
        return
    rows, sessions, seats = await _lock_checkout_seats(session, co)
    now = clock.now()
    for cs in rows:
        cs.active = False
    closing = [s for s in seats if s.status == QUOTED]
    for seat in closing:
        seat.status = CLOSED
        seat.close_type = CLOSE_PAID
        seat.closed_at = now
        seat.version += 1
    co.status = CHECKOUT_COMPLETED
    co.completed_at = now
    co.version += 1
    await session.flush()
    for seat in closing:
        add_seat_event(
            session,
            seat,
            EV_CLOSED,
            SYSTEM,
            now,
            {"close_type": CLOSE_PAID, "order_id": str(order_id)},
        )
    await _publish_by_session(
        session,
        sessions,
        closing,
        "SEAT_CLOSED",
        {"close_type": CLOSE_PAID, "checkout_id": str(co.id), "order_id": str(order_id)},
        actor=SYSTEM,
    )
    for ts in sessions.values():
        await release_if_empty(session, ts, actor=SYSTEM)


# ---------- 代结账转欠款、登记坏账 ----------


async def _close_seats(
    session: AsyncSession, data: CloseSeatsIn, *, actor: Principal, debt: bool
) -> list[SessionOut]:
    _require_staff(actor)
    sessions, seats = await lock_sessions_of(session, data.seat_ids)
    now = clock.now()
    end = data.ended_at or now
    for seat in seats:
        require_active(seat)
        if debt and seat.user_id is None:
            raise Conflict("SES_DEBT_NEEDS_BOUND", f"{seat.label} 没有绑定顾客，只能登记坏账")
        if not debt and seat.user_id is not None:
            raise Conflict("SES_WRITE_OFF_NEEDS_UNBOUND", f"{seat.label} 已绑定顾客，请转欠款")
        _check_end(seat, end, now)
    items = await _items(session, seats, {s.id: end for s in seats})
    if debt:
        orders = await txn.create_debt_orders(session, items=items, actor=actor)
    else:
        orders = await txn.create_write_off_orders(session, items=items, actor=actor)
    status, close_type = (
        (CLOSED_WITH_DEBT, CLOSE_DEBT) if debt else (WRITTEN_OFF, CLOSE_WRITTEN_OFF)
    )
    for seat in seats:
        seat.status = status
        seat.close_type = close_type
        seat.closed_at = now
        seat.billing_end_at = end
        seat.version += 1
    await session.flush()
    for seat, order in zip(seats, orders, strict=True):
        ts = sessions[seat.table_session_id]
        add_seat_event(
            session,
            seat,
            EV_CLOSED,
            actor,
            now,
            {"close_type": close_type, "order_id": str(order.id), "reason": data.reason},
        )
        payload = {
            "seat_id": str(seat.id),
            "order_id": str(order.id),
            "total_fen": order.total_fen,
            "reason": data.reason,
        }
        if debt:
            payload["user_id"] = str(seat.user_id)
            await publish(
                session,
                ts,
                "STAFF_CHECKOUT_DEBT",
                payload,
                actor=actor,
                source_type="STAFF_REPORTED",
                extra_refs={"seat_id": str(seat.id)},
            )
        else:
            await publish(
                session,
                ts,
                "SEAT_WRITTEN_OFF",
                payload,
                actor=actor,
                source_type="STAFF_REPORTED",
                extra_refs={"seat_id": str(seat.id)},
            )
        await publish(
            session,
            ts,
            "SEAT_CLOSED",
            {"seat_ids": [str(seat.id)], "close_type": close_type, "order_id": str(order.id)},
            actor=actor,
        )
        await audit.record(
            session,
            actor=actor,
            action="ses.checkout.debt" if debt else "ses.checkout.write_off",
            target_type="seat",
            target_id=seat.id,
            before={"status": ACTIVE, "label": seat.label},
            after={
                "status": status,
                "billing_end_at": end.isoformat(),
                "order_id": str(order.id),
                "total_fen": order.total_fen,
            },
            reason=data.reason,
        )
    out = []
    for ts in sessions.values():
        ts.version += 1
        await release_if_empty(session, ts, actor=actor)
        out.append(await session_out(session, ts))
    return out


async def close_with_debt(
    session: AsyncSession, data: CloseSeatsIn, *, actor: Principal
) -> list[SessionOut]:
    """代结账转欠款（R17）：已绑定玩家，每人一张欠款订单。"""
    return await _close_seats(session, data, actor=actor, debt=True)


async def write_off(
    session: AsyncSession, data: CloseSeatsIn, *, actor: Principal
) -> list[SessionOut]:
    """登记坏账（R34）：未绑定玩家，坏账订单不计入收入。"""
    return await _close_seats(session, data, actor=actor, debt=False)
