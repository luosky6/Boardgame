"""TXN 登记到 IAM 的注销检查（S39 spec §2）：欠款、没付清的订单、没完成的退款、没退的押金。

导入本模块即完成登记（app.main 导入一次）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.reasons import Reason
from app.iam import service as iam
from app.txn.service import leaving
from app.txn.service.orders import has_outstanding_debt


async def debt(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await has_outstanding_debt(session, user_id):
        return Reason("你还有没结清的欠款，请先付清再注销", "TXN_DEBT")
    return None


async def open_order(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """不拦的话，注销后又付款，钱会进到没有主人的账号。"""
    if await leaving.has_open_order(session, user_id):
        return Reason("你还有没付清的订单，请先付清，或等订单过期后再注销", "TXN_ORDER_OPEN")
    return None


async def refund_pending(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await leaving.has_unfinished_refund(session, user_id):
        return Reason("你有一笔退款还没完成，完成后才能注销", "TXN_REFUND_PENDING")
    return None


async def deposit_held(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await leaving.has_deposit_held(session, user_id):
        return Reason("你的押金还没退回，退回后才能注销", "TXN_DEPOSIT_HELD")
    return None


for _check in (debt, open_order, refund_pending, deposit_held):
    iam.register_deletion_check(_check)
