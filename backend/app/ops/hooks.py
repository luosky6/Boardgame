"""OPS 的事件订阅（S8a spec §3、§4）：归位工单随库存状态生成、完成、取消；
异常随结账、支付、租借（S12b）事件打开、关闭。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ops.service import exceptions, tickets
from app.plt.service.events import Event, subscribe


def _ref(event: Event, key: str) -> uuid.UUID | None:
    v = event.payload.get(key) or event.envelope.get("entity_refs", {}).get(key)
    return uuid.UUID(v) if v else None


# ---------- 归位工单 ----------


@subscribe("ops.reshelve", "GAME_TO_RESHELVE", "GAME_RESHELVED", "GAME_PLACED")
async def on_copy(session: AsyncSession, event: Event) -> None:
    copy_id = uuid.UUID(event.payload["copy_id"])
    if event.event_type == "GAME_TO_RESHELVE":
        table_id = _ref(event, "table_id")
        assert table_id is not None
        await tickets.on_to_reshelve(session, copy_id, table_id)
    elif event.event_type == "GAME_RESHELVED":
        await tickets.on_reshelved(session, copy_id)
    else:
        await tickets.on_placed(session, copy_id)


# ---------- 异常 ----------


@subscribe("ops.debt", "STAFF_CHECKOUT_DEBT", "SEAT_WRITTEN_OFF", "ORDER_PAID")
async def on_debt(session: AsyncSession, event: Event) -> None:
    order_id = _ref(event, "order_id")
    if order_id is None:
        return
    if event.event_type == "ORDER_PAID":
        await exceptions.resolve(session, "DEBT", "ORDER", order_id)
        return
    await exceptions.raise_case(
        session,
        "DEBT" if event.event_type == "STAFF_CHECKOUT_DEBT" else "BAD_DEBT",
        "ORDER",
        order_id,
        table_id=_ref(event, "table_id"),
        amount_fen=event.payload.get("total_fen"),
        detail={"reason": event.payload.get("reason")},
    )


@subscribe("ops.payment", "PAYMENT_AMOUNT_MISMATCH", "PAYMENT_ON_VOID_ORDER")
async def on_payment(session: AsyncSession, event: Event) -> None:
    payment_id = uuid.UUID(event.payload["payment_id"])
    if event.event_type == "PAYMENT_AMOUNT_MISMATCH":
        await exceptions.raise_case(
            session,
            "PAYMENT_MISMATCH",
            "PAYMENT",
            payment_id,
            amount_fen=event.payload.get("got_fen"),
            detail={
                "expected_fen": event.payload.get("expected_fen"),
                "got_fen": event.payload.get("got_fen"),
                "order_id": event.envelope.get("entity_refs", {}).get("order_id"),
            },
        )
    else:
        await exceptions.raise_case(
            session,
            "PAID_ON_VOID",
            "PAYMENT",
            payment_id,
            amount_fen=event.payload.get("paid_fen"),
            detail={"order_id": event.payload.get("order_id")},
        )


@subscribe("ops.refund", "REFUND_FAILED")
async def on_refund_failed(session: AsyncSession, event: Event) -> None:
    """线上退款没有退成（S28e）：由店员重新退款或线下处理后关闭。"""
    await exceptions.raise_case(
        session,
        "REFUND_FAILED",
        "REFUND",
        uuid.UUID(event.payload["refund_id"]),
        amount_fen=event.payload["amount_fen"],
        detail={"order_id": event.payload["order_id"]},
    )


@subscribe("ops.overtime", "SEAT_CLOSED", "SEAT_REMOVED", "SEATS_MOVED", "TABLE_RELEASED")
async def on_seats_left(session: AsyncSession, event: Event) -> None:
    ts_id = _ref(event, "from_session_id") or _ref(event, "table_session_id")
    if ts_id is not None:
        await exceptions.on_seats_left(session, ts_id)


@subscribe("ops.rental", "RENTAL_OVERDUE", "RENTAL_EXTENDED", "RENTAL_RETURNED", "RENTAL_LOST")
async def on_rental(session: AsyncSession, event: Event) -> None:
    """租借逾期打开异常；延期、归还、丢失时关闭（S12b spec §3）。"""
    rental_id = uuid.UUID(event.payload["rental_id"])
    if event.event_type == "RENTAL_OVERDUE":
        await exceptions.raise_case(
            session,
            "RENTAL_OVERDUE",
            "RENTAL",
            rental_id,
            detail={"copy_id": event.payload["copy_id"]},
        )
    else:
        await exceptions.resolve(session, "RENTAL_OVERDUE", "RENTAL", rental_id)


@subscribe("ops.device", "DEVICE_OFFLINE", "DEVICE_ONLINE")
async def on_device(session: AsyncSession, event: Event) -> None:
    """读写器离线打开异常，恢复时自动关闭（IoT I0 spec §7）。"""
    device_id = uuid.UUID(event.payload["device_id"])
    if event.event_type == "DEVICE_OFFLINE":
        await exceptions.raise_case(
            session, "DEVICE_OFFLINE", "DEVICE", device_id, detail={"code": event.payload["code"]}
        )
    else:
        await exceptions.resolve(session, "DEVICE_OFFLINE", "DEVICE", device_id)
