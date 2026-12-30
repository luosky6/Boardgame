"""顾客线上支付：订单码页面、发起支付、回调、状态查询（S5a spec §4.4，TXN-05）。

支付事实只认服务端验签的回调或主动查询的结果；客户端返回的"成功"只用来跳转页面。
回调幂等：加锁 + 状态检查，重放只入账一次（AC-07）。
加锁顺序一律先订单、后支付（S28a）：发起支付也是这个顺序，反过来会死锁。
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr import service as mbr
from app.plt.service import events
from app.txn.adapters.pay import Notification, PayRequest, SignatureError, get_provider
from app.txn.models import (
    CLOSED,
    CONFIRMED,
    FAILED,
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
from app.txn.service.settings import get_settings as get_txn_settings

logger = logging.getLogger("app.txn.pay")

SYSTEM = Principal(actor_type="SYSTEM", actor_id="pay-callback")
SWEEP_BATCH = 50  # 定时任务一次最多处理的超时支付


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


async def settle_stale(session: AsyncSession, pay_code: str, *, user: Principal) -> None:
    """发起支付之前：处理这张订单过期的旧支付（S32 §4），免得顾客两笔都付。

    和定时任务同一套：先查单、关单再改本地。用自己的事务，在 initiate 锁订单之前做完；
    没有过期支付时（绝大多数）只用请求自己的连接。只查列，不在 session 里留下订单的旧值。
    """
    stale = await session.scalar(
        select(Payment.id)
        .join(SalesOrder, SalesOrder.id == Payment.order_id)
        .where(
            SalesOrder.pay_code == pay_code,
            SalesOrder.store_id == current_store_id(),
            # 不是付款人的不处理，由 initiate 按"订单不存在"拒绝
            or_(SalesOrder.bill_to_user_id.is_(None), SalesOrder.bill_to_user_id == user.user_id),
            Payment.status == INITIATED,
            Payment.expires_at <= clock.now(),
        )
    )
    if stale is None:
        return
    try:
        async with UnitOfWork() as own:
            await settle_overdue(own, stale)
    except Exception as e:  # noqa: BLE001 — 不知道旧的付没付，不能开新的一笔
        logger.exception("过期支付处理失败", extra={"payment_id": str(stale)})
        raise _unsettled() from e


def _unsettled() -> Conflict:
    return Conflict("TXN_PAYMENT_UNSETTLED", "上一笔支付还没有结果，请稍后再试")


async def initiate(session: AsyncSession, pay_code: str, *, user: Principal) -> PayInitOut:
    """为订单的未付金额发起线上支付。同一订单只保留一笔进行中的支付。

    过期的旧支付由调用方先用 settle_stale 处理；这里碰到就拒绝，不在本地直接关掉。
    """
    order = await _order_by_code(session, pay_code, user, lock=True)
    # 等平台下单时报价可能过期，拿着锁，注销要等这笔支付有记录（S39）
    assert user.user_id is not None
    await iam.require_user(session, user.user_id)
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
        raise _unsettled()
    openid = await iam.wechat_openid(session, user.user_id)
    payment = Payment(
        id=new_id(),
        store_id=order.store_id,
        order_id=order.id,
        channel=WECHAT,
        amount_fen=due,
        status=INITIATED,
        payer_user_id=user.user_id,
        created_at=now,
        expires_at=now + timedelta(minutes=(await get_txn_settings(session)).pay_timeout_minutes),
    )
    session.add(payment)
    await session.flush()
    # 下单在事务里：提交失败时顾客拿不到支付参数，平台上的空单不会被付
    payment.prepay = await asyncio.to_thread(
        get_provider().create,
        PayRequest(
            payment_id=str(payment.id),
            amount_fen=due,
            description=f"订单 {order.code}",
            payer_openid=openid,
        ),
    )
    await session.flush()
    return PayInitOut(payment_id=payment.id, amount_fen=due, payload=payment.prepay)


async def _lock(session: AsyncSession, payment_id: uuid.UUID) -> tuple[SalesOrder, Payment] | None:
    """先锁订单、再锁支付，并读取最新值。支付不存在返回 None。"""
    order_id = await session.scalar(select(Payment.order_id).where(Payment.id == payment_id))
    if order_id is None:
        return None
    fresh = {"populate_existing": True}
    order = (
        await session.execute(
            select(SalesOrder).where(SalesOrder.id == order_id).with_for_update(),
            execution_options=fresh,
        )
    ).scalar_one()
    payment = (
        await session.execute(
            select(Payment).where(Payment.id == payment_id).with_for_update(),
            execution_options=fresh,
        )
    ).scalar_one()
    return order, payment


async def _confirm(session: AsyncSession, note: Notification) -> bool:
    """确认一条验签通过的通知。返回是否已入账（含之前已入账的重放）。"""
    try:
        payment_id = uuid.UUID(note.out_trade_no)
    except ValueError:
        return False
    locked = await _lock(session, payment_id)
    if locked is None:
        logger.warning("支付回调找不到支付记录")
        return False
    order, payment = locked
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


async def settle_overdue(session: AsyncSession, payment_id: uuid.UUID) -> None:
    """处理一笔过了超时时间的支付（S28a §3）：已付的入账，没付的通知平台关单再关闭。

    先问平台、再加锁：等平台回复时不占着订单。平台报错时抛异常，支付保持进行中，下次再试。
    """
    provider = get_provider()
    ref = str(payment_id)
    note = await asyncio.to_thread(provider.query, ref)
    paid = note is not None and note.success
    if not paid and not await asyncio.to_thread(provider.close, ref):
        # 查单之后、关单之前刚好付了
        note = await asyncio.to_thread(provider.query, ref)
        paid = note is not None and note.success
        if not paid:
            raise RuntimeError("平台关单说已支付，但查不到支付结果")
    if paid:
        assert note is not None
        if await _confirm(session, note):
            return
    locked = await _lock(session, payment_id)
    if locked is None or locked[1].status != INITIATED:
        return  # 等平台回复期间已由回调或别的请求处理
    payment = locked[1]
    # 平台收了钱但金额对不上：_confirm 已报异常，由店员处理；这里结束它，不让订单一直卡住
    payment.status = FAILED if paid else CLOSED
    payment.closed_at = clock.now()
    payment.version += 1
    await session.flush()


async def sweep_overdue(session: AsyncSession) -> int:
    """定时任务：处理顾客没付也没回来的超时支付。每笔单独一个事务，返回处理成功的笔数。"""
    ids = await session.scalars(
        select(Payment.id)
        .where(
            Payment.store_id == current_store_id(),
            Payment.status == INITIATED,
            Payment.expires_at <= clock.now(),
        )
        .order_by(Payment.expires_at)
        .limit(SWEEP_BATCH)
    )
    done = 0
    for payment_id in list(ids):
        try:
            async with UnitOfWork() as own:
                await settle_overdue(own, payment_id)
            done += 1
        except Exception:  # noqa: BLE001 — 一笔出错不影响其他，下一分钟再试
            logger.exception("超时支付处理失败", extra={"payment_id": str(payment_id)})
    return done


async def payment_status(
    session: AsyncSession, payment_id: uuid.UUID, *, user: Principal
) -> PaymentStatusOut:
    """C-08 轮询。超时还没回调的，向支付平台主动查询一次；仍未支付就关闭。"""
    payment = (
        await session.execute(
            select(Payment).where(Payment.id == payment_id, Payment.payer_user_id == user.user_id)
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFound("TXN_PAYMENT_NOT_FOUND", "支付不存在")
    if payment.status == INITIATED and payment.expires_at and payment.expires_at <= clock.now():
        await settle_overdue(session, payment_id)
        await session.refresh(payment)
    order = await load_order(session, payment.order_id)
    return PaymentStatusOut(
        payment_id=payment.id,
        order_code=order.code,
        channel=payment.channel,
        status=payment.status,
        order_status=order.status,
        overpaid=order.overpaid,
        amount_fen=payment.amount_fen,
        expires_at=payment.expires_at,
        server_time=clock.now(),
    )
