"""TXN 给 DAT 的只读统计接口（S9c spec §7a）：只查本模块的表，不含付款人等个人资料。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.txn.models import (
    CONFIRMED,
    LINE_SEAT_TIME,
    PAID,
    SRC_DEPOSIT,
    SRC_PRODUCT,
    SRC_RENTAL_DEPOSIT,
    SRC_RENTAL_FEE,
    SRC_TOPUP,
    TIME_SOURCES,
    OrderLine,
    Payment,
    Product,
    SalesOrder,
)


@dataclass(frozen=True)
class OrderStat:
    business_day: date
    code: str
    source_type: str
    status: str
    total_fen: int
    paid_fen: int
    refunded_fen: int


async def stat_orders(session: AsyncSession, first: date, last: date) -> list[OrderStat]:
    """营业日在 [first, last] 内的订单（导出用）。"""
    rows = await session.execute(
        select(
            SalesOrder.business_day,
            SalesOrder.code,
            SalesOrder.source_type,
            SalesOrder.status,
            SalesOrder.total_fen,
            SalesOrder.paid_fen,
            SalesOrder.refunded_fen,
        )
        .where(
            SalesOrder.store_id == current_store_id(),
            SalesOrder.business_day.between(first, last),
        )
        .order_by(SalesOrder.business_day, SalesOrder.code)
    )
    return [OrderStat(*r) for r in rows.all()]


NOT_SPEND = (SRC_TOPUP, SRC_DEPOSIT, SRC_RENTAL_DEPOSIT)


async def spend_by_user(session: AsyncSession, since: datetime) -> dict[uuid.UUID, int]:
    """since 之后确认的、本人付款的支付合计（分），不含储值充值和押金；退款不扣减（S13b）。"""
    rows = await session.execute(
        select(Payment.payer_user_id, func.sum(Payment.amount_fen))
        .join(SalesOrder, SalesOrder.id == Payment.order_id)
        .where(
            Payment.store_id == current_store_id(),
            Payment.status == CONFIRMED,
            Payment.payer_user_id.is_not(None),
            Payment.confirmed_at >= since,
            SalesOrder.source_type.not_in(NOT_SPEND),
        )
        .group_by(Payment.payer_user_id)
    )
    return {u: int(n) for u, n in rows.all() if u}


async def seat_time_fees(session: AsyncSession) -> dict[uuid.UUID, int]:
    """已付清的时长费订单里，每个玩家的时长费（标价，不扣优惠；S17 spec §3.1）。"""
    rows = await session.execute(
        select(OrderLine.ref_id, func.sum(OrderLine.amount_fen))
        .join(SalesOrder, SalesOrder.id == OrderLine.order_id)
        .where(
            SalesOrder.store_id == current_store_id(),
            SalesOrder.source_type.in_(TIME_SOURCES),
            SalesOrder.status == PAID,
            OrderLine.kind == LINE_SEAT_TIME,
            OrderLine.ref_type == "SEAT",
        )
        .group_by(OrderLine.ref_id)
    )
    return {sid: int(n) for sid, n in rows.all() if sid}


async def rental_fee_income(session: AsyncSession) -> dict[uuid.UUID, int]:
    """已付清的租借费用订单（租金、逾期费、赔偿），按租借 ID 合计"已付 − 已退"（S17）。"""
    rows = await session.execute(
        select(SalesOrder.source_id, func.sum(SalesOrder.paid_fen - SalesOrder.refunded_fen))
        .where(
            SalesOrder.store_id == current_store_id(),
            SalesOrder.source_type == SRC_RENTAL_FEE,
            SalesOrder.status == PAID,
        )
        .group_by(SalesOrder.source_id)
    )
    return {rid: int(n) for rid, n in rows.all()}


@dataclass(frozen=True)
class PointsBasis:
    """消费积分的计算依据（S18 spec §2）：实付和各用户的分配权重（分）。"""

    order_id: uuid.UUID
    source_type: str
    paid_fen: int
    weights: dict[uuid.UUID, int]


POINTS_SOURCES = (*TIME_SOURCES, SRC_PRODUCT)


async def points_basis(session: AsyncSession, order_id: uuid.UUID) -> PointsBasis | None:
    """已付清的时长费 / 下单即付商品订单。结账订单按玩家时长费标价分给绑定用户（访客没有用户，
    不分）；欠款补缴按欠款人；下单即付按付款人。其他订单返回 None。"""
    order = await session.get(SalesOrder, order_id)
    if order is None or order.status != PAID or order.source_type not in POINTS_SOURCES:
        return None
    paid = min(order.paid_fen, order.total_fen)  # 多收的部分不算实付（S51）
    weights: dict[uuid.UUID, int] = {}
    if order.source_type == SRC_PRODUCT:
        payers = await session.scalars(
            select(Payment.payer_user_id).where(
                Payment.order_id == order.id, Payment.status == CONFIRMED
            )
        )
        users = [u for u in payers if u]
        if users:
            weights[users[0]] = paid
    elif order.bill_to_user_id is not None:
        weights[order.bill_to_user_id] = paid
    else:
        lines = await session.scalars(
            select(OrderLine).where(
                OrderLine.order_id == order.id, OrderLine.kind == LINE_SEAT_TIME
            )
        )
        for ln in lines:
            uid = (ln.snapshot or {}).get("user_id")
            if uid and ln.amount_fen > 0:
                key = uuid.UUID(str(uid))
                weights[key] = weights.get(key, 0) + ln.amount_fen
        # 结账单的分母是全部玩家（含访客）的标价，访客那份不发
        total = sum(
            ln
            for ln in await session.scalars(
                select(OrderLine.amount_fen).where(
                    OrderLine.order_id == order.id, OrderLine.kind == LINE_SEAT_TIME
                )
            )
        )
        if total > 0:
            weights = {u: w * paid // total for u, w in weights.items()}
        else:
            weights = {}
    return PointsBasis(order.id, order.source_type, paid, weights)


async def product_names(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = await session.execute(
        select(Product.id, Product.name).where(
            Product.store_id == current_store_id(), Product.id.in_(ids)
        )
    )
    return {i: n for i, n in rows.all()}
