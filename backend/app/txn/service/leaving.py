"""用户注销前，和钱有关的事是否都处理完了（S39 spec §2）。只查询，不修改。"""

import uuid

from sqlalchemy import and_, case, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core import clock
from app.txn.models import CONFIRMED as PAYMENT_CONFIRMED
from app.txn.models import (
    DEPOSIT_SOURCES,
    INITIATED,
    PAID,
    PAYABLE,
    QUOTED,
    REFUND_PENDING,
    SERVED_SOURCES,
    Payment,
    Refund,
    SalesOrder,
)


async def _any(session: AsyncSession, *where: ColumnElement[bool]) -> bool:
    return bool(await session.scalar(select(exists().where(*where))))


async def has_open_order(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """还能付款的报价单（未过期或已付过一部分），或正在支付的订单；欠款另查。

    已付超过应付的由 has_unfinished_refund 说明，退完就不再拦。
    """
    paying = exists().where(Payment.order_id == SalesOrder.id, Payment.status == INITIATED)
    return await _any(
        session,
        SalesOrder.bill_to_user_id == user_id,
        SalesOrder.status == QUOTED,
        or_(
            and_(SalesOrder.paid_fen > 0, SalesOrder.paid_fen < SalesOrder.total_fen),
            and_(SalesOrder.paid_fen == 0, SalesOrder.quote_expires_at.is_(None)),
            and_(SalesOrder.paid_fen == 0, SalesOrder.quote_expires_at > clock.now()),
            paying,
        ),
    )


async def has_unfinished_refund(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """平台还在处理的退款，或多收还没退的钱；订单是他的，或钱是他付的。"""
    if await _any(
        session,
        Refund.status == REFUND_PENDING,
        Refund.payment_id == Payment.id,
        Refund.order_id == SalesOrder.id,
        or_(SalesOrder.bill_to_user_id == user_id, Payment.payer_user_id == user_id),
    ):
        return True
    paid_by_user = exists().where(
        Payment.order_id == SalesOrder.id,
        Payment.payer_user_id == user_id,
        Payment.status == PAYMENT_CONFIRMED,
    )
    # 和 SalesOrder.overcollected_fen 同一口径
    keep = case(
        (
            or_(
                SalesOrder.status == PAID,
                and_(SalesOrder.source_type.in_(SERVED_SOURCES), SalesOrder.status.in_(PAYABLE)),
            ),
            SalesOrder.total_fen,
        ),
        else_=0,
    )
    return await _any(
        session,
        SalesOrder.overpaid.is_(True),
        SalesOrder.paid_fen - keep > SalesOrder.overpaid_refunded_fen,
        or_(SalesOrder.bill_to_user_id == user_id, paid_by_user),
    )


async def has_deposit_held(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """已付、没退完也没没收的押金；正在退的由 has_unfinished_refund 说明。"""
    refunding = exists().where(Refund.order_id == SalesOrder.id, Refund.status == REFUND_PENDING)
    return await _any(
        session,
        SalesOrder.bill_to_user_id == user_id,
        SalesOrder.source_type.in_(DEPOSIT_SOURCES),
        SalesOrder.status == PAID,
        SalesOrder.forfeited_at.is_(None),
        SalesOrder.refunded_fen < SalesOrder.paid_fen,
        ~refunding,
    )
