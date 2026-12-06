"""TXN 给 DAT 的只读统计接口（S9c spec §7a）：只查本模块的表，不含付款人等个人资料。"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.txn.models import SalesOrder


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
