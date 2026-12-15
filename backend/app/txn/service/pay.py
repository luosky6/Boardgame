"""顾客线上支付：订单码页面、发起支付、回调、状态查询（S5a spec §4.4，TXN-05）。

支付事实只认服务端验签的回调或主动查询的结果；客户端返回的"成功"只用来跳转页面。
回调幂等：支付行加锁 + 状态检查，重放只入账一次（AC-07）。
"""

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.mbr import service as mbr
from app.plt.service import events
from app.txn.adapters.pay import Notification, PayRequest, SignatureError, get_provider
from app.txn.models import (
    CLOSED,
    CONFIRMED,
    INITIATED,
    LINE_COUPON,
    LINE_SEAT_TIME,
    OUTSTANDING,
    QUOTED,
    SRC_CHECKOUT,
    SRC_TOPUP,
    WECHAT,
    OrderLine,
    Payment,
    SalesOrder,
)
from app.txn.schemas import (
    PayCouponOption,
    PayInitOut,
    PayLineOut,
    PaymentStatusOut,
    PayOrderOut,
)
from app.txn.service import coupons, sales
from app.txn.service.orders import (
    apply_payment,
    ensure_payable,
    has_initiated_payment,
    is_expired,
    load_order,
    mark_paid,
    wallet_cap,
    wallet_price,
)

logger = logging.getLogger("app.txn.pay")

SYSTEM = Principal(actor_type="SYSTEM", actor_id="pay-callback")


async def _order_by_code(
    session: AsyncSession, pay_code: str, user: Principal, *, lock: bool = False
) -> SalesOrder:
    stmt = select(SalesOrder).where(
        SalesOrder.pay_code == pay_code, SalesOrder.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    order = (await session.execute(stmt)).scalar_one_or_none()
    # 欠款订单只有欠款人本人能看到（不暴露别人的消费，也不暴露订单是否存在）
    if order is None or (
        order.bill_to_user_id is not None and order.bill_to_user_id != user.user_id
    ):
        raise NotFound("TXN_ORDER_NOT_FOUND", "订单不存在")
    return order


async def pay_view(session: AsyncSession, pay_code: str, *, user: Principal) -> PayOrderOut:
    order = await _order_by_code(session, pay_code, user)
    lines = list(
        (
            await session.execute(
                select(OrderLine).where(OrderLine.order_id == order.id).order_by(OrderLine.seq)
            )
        ).scalars()
    )
    live = coupons.live_coupon_lines(lines)
    now = clock.now()
    assert user.user_id is not None
    changeable = await _coupon_changeable(session, order, now)
    options = await _coupon_options(session, order, lines, user.user_id, now) if changeable else []
    _, wallet_fen = await wallet_price(session, order)
    cap = await wallet_cap(session, order)
    assert user.user_id is not None
    return PayOrderOut(
        code=order.code,
        status=order.status,
        kind=order.source_type,
        total_fen=order.total_fen,
        paid_fen=order.paid_fen,
        wallet_allowed=order.source_type != SRC_TOPUP and cap > 0,
        wallet_cap_fen=cap,
        wallet_price_fen=wallet_fen,
        my_wallet_fen=(await mbr.balance(session, user.user_id)).total_fen,
        due_fen=max(order.total_fen - order.paid_fen, 0)
        if order.status in ("QUOTED", OUTSTANDING)
        else 0,
        quote_expires_at=order.quote_expires_at,
        expired=is_expired(order, now),
        lines=[
            PayLineOut(
                description=x.description,
                desc_code=x.desc_code,
                desc_params=x.desc_params,
                minutes=x.minutes if x.kind == LINE_SEAT_TIME else None,
                amount_fen=x.amount_fen,
            )
            for x in lines
            if x.kind != LINE_COUPON or x in live  # 换掉的券和冲回行不显示
        ],
        server_time=now,
        coupon_changeable=changeable,
        coupons=options,
    )


async def _coupon_changeable(session: AsyncSession, order: SalesOrder, now: datetime) -> bool:
    return (
        order.source_type == SRC_CHECKOUT
        and order.status == QUOTED
        and not is_expired(order, now)
        and order.paid_fen == 0
        and not await has_initiated_payment(session, order.id)
    )


async def _coupon_options(
    session: AsyncSession,
    order: SalesOrder,
    lines: list[OrderLine],
    user_id: uuid.UUID,
    now: datetime,
) -> list[PayCouponOption]:
    """当前用的券（若是自己的）+ 我可用的券，各自在这张订单上能减多少。"""
    seats = coupons.coupon_seats(lines)
    current = await coupons.current_coupon(session, order.id)
    mine = [current] if current is not None and current.user_id == user_id else []
    mine += await coupons.usable_coupons(session, user_id, now)
    return [
        PayCouponOption(
            id=c.id,
            name=c.name,
            kind=c.kind,
            expires_at=c.expires_at,
            off_fen=sum(coupons.cuts_for(c, seats).values()),
            current=current is not None and c.id == current.id,
        )
        for c in mine
    ]


async def apply_coupon(
    session: AsyncSession, pay_code: str, coupon_id: uuid.UUID | None, *, user: Principal
) -> PayOrderOut:
    """C-07：换券 / 不用券（S10a spec §4.2）。只在报价中、未过期、没有付款时可以换。"""
    assert user.user_id is not None
    order = await _order_by_code(session, pay_code, user, lock=True)
    if not await _coupon_changeable(session, order, clock.now()):
        raise Conflict("TXN_COUPON_LOCKED_ORDER", "这张订单现在不能换券")
    await coupons.change(session, order, coupon_id, user_id=user.user_id, actor=user)
    if order.total_fen == 0:
        await mark_paid(session, order, actor=user)
    return await pay_view(session, pay_code, user=user)


async def pay_wallet(session: AsyncSession, pay_code: str, *, user: Principal) -> PayOrderOut:
    """C-07：顾客用自己的储值支付（可以替别人付），余额不够时部分支付（spec §4.6）。"""
    assert user.user_id is not None
    order = await _order_by_code(session, pay_code, user)
    await sales.pay_with_wallet(session, order.id, payer_user_id=user.user_id, actor=user)
    return await pay_view(session, pay_code, user=user)


async def initiate(session: AsyncSession, pay_code: str, *, user: Principal) -> PayInitOut:
    """为订单的未付金额发起线上支付。同一订单只保留一笔进行中的支付。"""
    order = await _order_by_code(session, pay_code, user, lock=True)
    ensure_payable(order)
    due = order.total_fen - order.paid_fen
    if due <= 0:
        raise Conflict("TXN_ORDER_NOT_PAYABLE", "订单已付清")
    now = clock.now()
    current = (
        await session.execute(
            select(Payment)
            .where(Payment.order_id == order.id, Payment.status == INITIATED)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if current is not None:
        if current.amount_fen == due and current.expires_at and current.expires_at > now:
            return PayInitOut(
                payment_id=current.id, amount_fen=current.amount_fen, payload=current.prepay or {}
            )
        current.status = CLOSED
        current.closed_at = now
        current.version += 1
        await session.flush()
    payment = Payment(
        id=new_id(),
        store_id=order.store_id,
        order_id=order.id,
        channel=WECHAT,
        amount_fen=due,
        status=INITIATED,
        payer_user_id=user.user_id,
        created_at=now,
        expires_at=now + timedelta(minutes=get_settings().pay_timeout_minutes),
    )
    session.add(payment)
    await session.flush()
    payment.prepay = get_provider().create(
        PayRequest(payment_id=str(payment.id), amount_fen=due, description=f"订单 {order.code}")
    )
    await session.flush()
    return PayInitOut(payment_id=payment.id, amount_fen=due, payload=payment.prepay)


async def _confirm(session: AsyncSession, note: Notification) -> bool:
    """确认一条验签通过的通知。返回是否已入账（含之前已入账的重放）。"""
    try:
        payment_id = uuid.UUID(note.out_trade_no)
    except ValueError:
        return False
    payment = (
        await session.execute(select(Payment).where(Payment.id == payment_id).with_for_update())
    ).scalar_one_or_none()
    if payment is None:
        logger.warning("支付回调找不到支付记录")
        return False
    if payment.status == CONFIRMED:
        return True  # 重放：已经入账，直接返回成功
    if not note.success:
        return False
    if note.amount_fen != payment.amount_fen:
        await events.publish(
            session,
            "PAYMENT_AMOUNT_MISMATCH",
            {
                "payment_id": str(payment.id),
                "expected_fen": payment.amount_fen,
                "got_fen": note.amount_fen,
            },
            entity_refs={"order_id": str(payment.order_id)},
            entity_key=f"order:{payment.order_id}",
            actor=SYSTEM,
            store_id=payment.store_id,
        )
        logger.warning("支付回调金额与支付记录不一致，未入账")
        return False
    order = (
        await session.execute(
            select(SalesOrder).where(SalesOrder.id == payment.order_id).with_for_update()
        )
    ).scalar_one()
    # 过期关闭之后才回调成功的支付照常入账（state-machines §6）
    payment.status = CONFIRMED
    payment.provider_txn_id = note.provider_txn_id
    payment.confirmed_at = clock.now()
    payment.version += 1
    await session.flush()
    await apply_payment(session, order, payment, actor=SYSTEM)
    return True


async def handle_callback(session: AsyncSession, headers: dict[str, str], body: bytes) -> bool:
    try:
        note = get_provider().verify(headers, body)
    except SignatureError as e:
        logger.warning("支付回调验签失败")
        raise AppError("TXN_BAD_SIGNATURE", "签名不正确", status_code=401) from e
    try:
        async with session.begin_nested():
            return await _confirm(session, note)
    except IntegrityError as e:  # 同一第三方流水号重复：已入账
        if "uq_payment_provider_txn" in str(e.orig):
            return True
        raise


async def payment_status(
    session: AsyncSession, payment_id: uuid.UUID, *, user: Principal
) -> PaymentStatusOut:
    """C-08 轮询。超时还没回调的，向支付平台主动查询一次；仍未支付就关闭。"""
    payment = (
        await session.execute(
            select(Payment)
            .where(Payment.id == payment_id, Payment.payer_user_id == user.user_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFound("TXN_PAYMENT_NOT_FOUND", "支付不存在")
    if payment.status == INITIATED and payment.expires_at and payment.expires_at <= clock.now():
        note = get_provider().query(str(payment.id))
        if note is not None and note.success:
            await _confirm(session, note)
        else:
            payment.status = CLOSED
            payment.closed_at = clock.now()
            payment.version += 1
            await session.flush()
    order = await load_order(session, payment.order_id)
    return PaymentStatusOut(
        payment_id=payment.id,
        status=payment.status,
        order_status=order.status,
        amount_fen=payment.amount_fen,
    )
