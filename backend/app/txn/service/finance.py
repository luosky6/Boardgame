"""财务列表（S5d spec §4.3）与顾客账单（§4.4）。"""

import uuid
from datetime import date, datetime

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.core.store import current_store_id
from app.iam import service as iam
from app.str import service as store
from app.txn.models import CONFIRMED, VOIDED, Payment, Refund, SalesOrder
from app.txn.schemas import OrderBrief, OrderOut, PaymentRow, RefundRow
from app.txn.service.orders import order_out


async def list_payments(
    session: AsyncSession, *, business_day: date | None, channel: str | None, limit: int
) -> list[PaymentRow]:
    stmt = (
        select(Payment, SalesOrder.code)
        .join(SalesOrder, SalesOrder.id == Payment.order_id)
        .where(Payment.store_id == current_store_id(), Payment.status == CONFIRMED)
    )
    if business_day is not None:
        start, end = await store.day_bounds(session, business_day)
        stmt = stmt.where(Payment.confirmed_at >= start, Payment.confirmed_at < end)
    if channel is not None:
        stmt = stmt.where(Payment.channel == channel)
    rows = await session.execute(stmt.order_by(Payment.confirmed_at.desc()).limit(limit))
    return [
        PaymentRow(
            id=p.id,
            order_id=p.order_id,
            order_code=code,
            channel=p.channel,
            amount_fen=p.amount_fen,
            confirmed_at=p.confirmed_at,
            by_staff=p.recorded_by is not None,
        )
        for p, code in rows.all()
    ]


async def list_refunds(
    session: AsyncSession, *, business_day: date | None, channel: str | None, limit: int
) -> list[RefundRow]:
    stmt = (
        select(Refund, SalesOrder.code, Payment.channel)
        .join(SalesOrder, SalesOrder.id == Refund.order_id)
        .join(Payment, Payment.id == Refund.payment_id)
        .where(Refund.store_id == current_store_id())
    )
    if business_day is not None:
        start, end = await store.day_bounds(session, business_day)
        stmt = stmt.where(Refund.created_at >= start, Refund.created_at < end)
    if channel is not None:
        stmt = stmt.where(Refund.channel == channel)
    rows = (await session.execute(stmt.order_by(Refund.created_at.desc()).limit(limit))).all()
    names = await iam.staff_names(
        session, list({r.created_by for r, _, _ in rows if r.created_by is not None})
    )
    return [
        RefundRow(
            id=r.id,
            order_id=r.order_id,
            order_code=code,
            channel=r.channel,
            paid_channel=paid,
            by_name=names.get(r.created_by) if r.created_by else None,
            amount_fen=r.amount_fen,
            status=r.status,
            reason=r.reason,
            created_at=r.created_at,
            completed_at=r.completed_at,
        )
        for r, code, paid in rows
    ]


def _mine(user_id: uuid.UUID):  # type: ignore[no-untyped-def]
    """付款人是我：bill_to 是我，或者订单上有一笔由我付的已确认支付。"""
    paid_by_me = exists().where(
        Payment.order_id == SalesOrder.id,
        Payment.payer_user_id == user_id,
        Payment.status == CONFIRMED,
    )
    return (
        SalesOrder.store_id == current_store_id(),
        or_(SalesOrder.bill_to_user_id == user_id, paid_by_me),
        or_(SalesOrder.status != VOIDED, SalesOrder.paid_fen > 0),
    )


async def my_orders(
    session: AsyncSession, user_id: uuid.UUID, *, before: datetime | None, limit: int
) -> list[OrderBrief]:
    stmt = select(SalesOrder).where(*_mine(user_id))
    if before is not None:
        stmt = stmt.where(SalesOrder.created_at < before)
    rows = await session.execute(stmt.order_by(SalesOrder.created_at.desc()).limit(limit))
    return [OrderBrief.model_validate(o) for o in rows.scalars()]


async def my_order(session: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID) -> OrderOut:
    order = (
        await session.execute(select(SalesOrder).where(SalesOrder.id == order_id, *_mine(user_id)))
    ).scalar_one_or_none()
    if order is None:
        raise NotFound("TXN_ORDER_NOT_FOUND", "订单不存在")
    return await order_out(session, order)
