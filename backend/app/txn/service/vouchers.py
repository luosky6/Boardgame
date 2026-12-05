"""团购券核销（TXN-06，S5c spec §4.5）。核销 = 一笔渠道 VOUCHER 的已确认支付 + 一条核销记录。"""

import re
import uuid
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.money import round_half_up
from app.core.store import current_store_id
from app.plt.service import audit, events
from app.txn.models import (
    CONFIRMED,
    FIXED_AMOUNT,
    LINE_REDEMPTION,
    LINE_SEAT_TIME,
    REDEEMED,
    SRC_CHECKOUT,
    SRC_PRODUCT,
    SRC_SEAT_DEBT,
    VOUCHER,
    OrderLine,
    Payment,
    SalesOrder,
    VoucherRedemption,
    VoucherType,
)
from app.txn.schemas import OrderOut, VoucherRedeemIn
from app.txn.service.orders import (
    apply_payment,
    ensure_payable,
    has_initiated_payment,
    load_order,
    order_out,
)

VOUCHER_SOURCES = (SRC_CHECKOUT, SRC_SEAT_DEBT, SRC_PRODUCT)
_CODE_RE = re.compile(r"^[A-Z0-9-]{4,40}$")


def normalize_code(text: str) -> str:
    code = re.sub(r"\s+", "", text).upper()
    if not _CODE_RE.match(code):
        raise AppError("TXN_VOUCHER_CODE_INVALID", "券码应为 4~40 位字母、数字或短横线")
    return code


async def _hours_cover(
    session: AsyncSession, order: SalesOrder, seat_id: uuid.UUID | None, hours: int
) -> int:
    """抵扣 N 小时：该玩家时长费净额 × min(1, N×60 ÷ 计费分钟)。"""
    if seat_id is None:
        raise AppError("TXN_VOUCHER_SEAT_REQUIRED", "抵扣时长的券要选择玩家")
    lines = list(
        (await session.execute(select(OrderLine).where(OrderLine.order_id == order.id))).scalars()
    )
    seat_line = next((x for x in lines if x.kind == LINE_SEAT_TIME and x.ref_id == seat_id), None)
    if seat_line is None:
        raise AppError("TXN_VOUCHER_SEAT_INVALID", "这张订单里没有这个玩家的时长费")
    net = seat_line.amount_fen + sum(
        x.amount_fen
        for x in lines
        if x.kind == LINE_REDEMPTION and x.snapshot.get("seat_id") == str(seat_id)
    )
    minutes = seat_line.minutes or 0
    if minutes <= hours * 60:
        return max(net, 0)
    return max(round_half_up(Fraction(net * hours * 60, minutes)), 0)


async def redeem(
    session: AsyncSession, order_id: uuid.UUID, data: VoucherRedeemIn, *, actor: Principal
) -> OrderOut:
    order = await load_order(session, order_id, lock=True)
    ensure_payable(order)
    if order.source_type not in VOUCHER_SOURCES:
        raise Conflict("TXN_VOUCHER_NOT_ALLOWED", "会员卡和充值订单不能使用团购券")
    if await has_initiated_payment(session, order.id):
        raise Conflict("TXN_PAYMENT_IN_PROGRESS", "顾客正在手机上支付，请等支付结束后再核销")
    vt = (
        await session.execute(
            select(VoucherType).where(
                VoucherType.id == data.voucher_type_id,
                VoucherType.store_id == current_store_id(),
            )
        )
    ).scalar_one_or_none()
    if vt is None:
        raise NotFound("TXN_VOUCHER_TYPE_NOT_FOUND", "团购券类型不存在")
    if not vt.active:
        raise Conflict("TXN_VOUCHER_TYPE_INACTIVE", "这种团购券已停用")
    code = normalize_code(data.code)
    if vt.kind == FIXED_AMOUNT:
        assert vt.face_fen is not None
        cover = vt.face_fen
    else:
        assert vt.hours is not None
        cover = await _hours_cover(session, order, data.seat_id, vt.hours)
    amount = min(cover, order.total_fen - order.paid_fen)
    if amount <= 0:
        raise Conflict("TXN_VOUCHER_NOTHING_TO_COVER", "这张券在这张订单上没有可抵扣的金额")
    now = clock.now()
    payment = Payment(
        id=new_id(),
        store_id=order.store_id,
        order_id=order.id,
        channel=VOUCHER,
        amount_fen=amount,
        status=CONFIRMED,
        provider_txn_id=f"{vt.platform}:{code}:{new_id()}",
        recorded_by=actor.staff_id,
        created_at=now,
        confirmed_at=now,
    )
    red = VoucherRedemption(
        id=new_id(),
        store_id=order.store_id,
        voucher_type_id=vt.id,
        platform=vt.platform,
        code=code,
        order_id=order.id,
        payment_id=payment.id,
        seat_id=data.seat_id if vt.kind != FIXED_AMOUNT else None,
        amount_fen=amount,
        settle_price_fen=vt.settle_price_fen,
        status=REDEEMED,
        created_at=now,
        created_by=actor.staff_id,
    )
    try:
        async with session.begin_nested():
            session.add(payment)
            await session.flush()
            session.add(red)
            await session.flush()
    except IntegrityError as e:
        raise Conflict("TXN_VOUCHER_USED", "这张券已经核销过了") from e
    await apply_payment(session, order, payment, actor=actor)
    await events.publish(
        session,
        "VOUCHER_REDEEMED",
        {
            "redemption_id": str(red.id),
            "order_id": str(order.id),
            "payment_id": str(payment.id),
            "platform": vt.platform,
            "voucher_type_id": str(vt.id),
            "amount_fen": amount,
            "settle_price_fen": vt.settle_price_fen,
        },
        entity_refs={"order_id": str(order.id)},
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.voucher.redeem",
        target_type="sales_order",
        target_id=order.id,
        after={"payment_id": str(payment.id), "platform": vt.platform, "amount_fen": amount},
    )
    return await order_out(session, order)
