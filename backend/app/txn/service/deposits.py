"""押金订单：预约押金（S7a spec §4.1、§4.4、§4.7）、租借押金（S12b spec §4.1）。
RSV、GAM 通过这里创建、作废、退还、没收押金；GAM 还通过这里生成租借费用订单。

- 押金订单来源 RSV_DEPOSIT / RENTAL_DEPOSIT，source_id = 预约 / 租借 ID；付款人 = 预约人 / 租借人。
- 押金收款不算经营收入；没收（forfeited_at）后"已付 − 已退"计入收入（日报"押金没收"）。
- 退还走正常退款流程（原路退回），由系统操作。
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict
from app.txn.models import (
    DEPOSIT_SOURCES,
    LINE_DEPOSIT,
    LINE_RENTAL,
    OUTSTANDING,
    PAID,
    QUOTED,
    SRC_DEPOSIT,
    SRC_RENTAL_DEPOSIT,
    SRC_RENTAL_FEE,
    SalesOrder,
)
from app.txn.schemas import RefundIn
from app.txn.service import refunds
from app.txn.service.orders import (
    _create_order,
    _Line,
    has_initiated_payment,
    is_expired,
    load_order,
    publish,
    void_order,
)
from app.txn.service.sales import _expires_at


@dataclass(frozen=True)
class DepositState:
    order_id: uuid.UUID
    pay_code: str
    status: str  # QUOTED / PAID / VOIDED
    total_fen: int
    paid_fen: int
    refunded_fen: int
    expired: bool  # 待付且已过期
    payment_in_progress: bool
    forfeited: bool


async def _state(session: AsyncSession, order: SalesOrder) -> DepositState:
    return DepositState(
        order_id=order.id,
        pay_code=order.pay_code,
        status=order.status,
        total_fen=order.total_fen,
        paid_fen=order.paid_fen,
        refunded_fen=order.refunded_fen,
        expired=is_expired(order),
        payment_in_progress=await has_initiated_payment(session, order.id),
        forfeited=order.forfeited_at is not None,
    )


async def _load_deposit(session: AsyncSession, order_id: uuid.UUID) -> SalesOrder:
    order = await load_order(session, order_id, lock=True)
    assert order.source_type in DEPOSIT_SOURCES
    return order


async def create_deposit_order(
    session: AsyncSession,
    *,
    reservation_id: uuid.UUID,
    amount_fen: int,
    user_id: uuid.UUID,
    actor: Principal,
) -> DepositState:
    assert amount_fen > 0
    order = await _create_order(
        session,
        lines=[
            _Line(
                LINE_DEPOSIT,
                amount_fen,
                "预约押金",
                "RESERVATION",
                reservation_id,
                desc_code="RESERVATION_DEPOSIT",
            )
        ],
        source_type=SRC_DEPOSIT,
        source_id=reservation_id,
        status=QUOTED,
        bill_to_user_id=user_id,
        actor=actor,
        expires_at=await _expires_at(session),
    )
    return await _state(session, order)


async def create_rental_deposit_order(
    session: AsyncSession,
    *,
    rental_id: uuid.UUID,
    amount_fen: int,
    user_id: uuid.UUID,
    actor: Principal,
) -> DepositState:
    """租借押金订单（S12b spec §4.1）：不算收入，付清后 GAM 订阅 ORDER_PAID 生效租借。"""
    assert amount_fen > 0
    order = await _create_order(
        session,
        lines=[
            _Line(
                LINE_DEPOSIT,
                amount_fen,
                "租借押金",
                "RENTAL",
                rental_id,
                desc_code="RENTAL_DEPOSIT",
            )
        ],
        source_type=SRC_RENTAL_DEPOSIT,
        source_id=rental_id,
        status=QUOTED,
        bill_to_user_id=user_id,
        actor=actor,
        expires_at=await _expires_at(session),
    )
    return await _state(session, order)


@dataclass(frozen=True)
class FeeOrder:
    order_id: uuid.UUID
    pay_code: str
    total_fen: int


async def create_rental_fee_order(
    session: AsyncSession,
    *,
    rental_id: uuid.UUID,
    items: list[tuple[str, int, str]],
    user_id: uuid.UUID,
    actor: Principal,
) -> FeeOrder:
    """租借费用订单（S12b spec §4.4）：租金、逾期费、赔偿各一行（算经营收入），
    直接是待付欠款（OUTSTANDING），付清前顾客视为有欠款。
    items = [(名称, 分, 说明码)]，只收 > 0 的。"""
    lines = [
        _Line(LINE_RENTAL, fen, name, "RENTAL", rental_id, desc_code=code)
        for name, fen, code in items
        if fen > 0
    ]
    assert lines
    order = await _create_order(
        session,
        lines=lines,
        source_type=SRC_RENTAL_FEE,
        source_id=rental_id,
        status=OUTSTANDING,
        bill_to_user_id=user_id,
        actor=actor,
    )
    return FeeOrder(order_id=order.id, pay_code=order.pay_code, total_fen=order.total_fen)


async def deposit_state(session: AsyncSession, order_id: uuid.UUID) -> DepositState:
    return await _state(session, await load_order(session, order_id))


async def deposit_states(
    session: AsyncSession, order_ids: list[uuid.UUID]
) -> dict[uuid.UUID, DepositState]:
    return {oid: await deposit_state(session, oid) for oid in order_ids}


async def void_unpaid_deposit(
    session: AsyncSession, order_id: uuid.UUID, *, reason: str, actor: Principal
) -> bool:
    """作废未付的押金订单。已付返回 False（由调用方决定退还或没收）；正在支付时拒绝。"""
    order = await _load_deposit(session, order_id)
    if order.status != QUOTED:
        return False
    if order.paid_fen > 0 or await has_initiated_payment(session, order.id):
        raise Conflict("TXN_PAYMENT_IN_PROGRESS", "押金正在支付，请稍后再试")
    await void_order(session, order.id, actor=actor, reason=reason)
    return True


async def refund_deposit(
    session: AsyncSession, order_id: uuid.UUID, *, reason: str, actor: Principal
) -> int:
    """全额退还押金：每笔已确认支付退回未退的部分，返回本次退款合计。

    未付的订单作废（有进行中的支付时跳过，付清后由 RSV 再次触发退还）；已没收的不退。
    """
    order = await _load_deposit(session, order_id)
    if order.status == QUOTED:
        if order.paid_fen == 0 and not await has_initiated_payment(session, order.id):
            await void_order(session, order.id, actor=actor, reason=reason)
        return 0
    if order.forfeited_at is not None or not (order.status == PAID or order.overpaid):
        return 0
    opts = await refunds.refund_options(session, order.id)
    total = 0
    for opt in opts.options:
        if opt.refundable_fen <= 0:
            continue
        await refunds.refund(
            session,
            order.id,
            RefundIn(payment_id=opt.payment_id, amount_fen=opt.refundable_fen, reason=reason),
            actor=actor,
        )
        total += opt.refundable_fen
    return total


async def forfeit_deposit(
    session: AsyncSession, order_id: uuid.UUID, *, reason: str, actor: Principal
) -> bool:
    """没收押金（迟取消、爽约）：已付的订单记没收时刻；未付的作废。返回是否没收。"""
    order = await _load_deposit(session, order_id)
    if order.status == QUOTED:
        if order.paid_fen == 0 and not await has_initiated_payment(session, order.id):
            await void_order(session, order.id, actor=actor, reason=reason)
        return False
    if order.status != PAID or order.forfeited_at is not None:
        return False
    order.forfeited_at = clock.now()
    order.version += 1
    await session.flush()
    await publish(
        session,
        order,
        "DEPOSIT_FORFEITED",
        {"reason": reason, "amount_fen": order.paid_fen - order.refunded_fen},
        actor=actor,
    )
    return True


__all__ = [
    "DepositState",
    "FeeOrder",
    "create_deposit_order",
    "create_rental_deposit_order",
    "create_rental_fee_order",
    "deposit_state",
    "deposit_states",
    "forfeit_deposit",
    "refund_deposit",
    "void_unpaid_deposit",
]
