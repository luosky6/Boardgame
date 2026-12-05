"""退款（TXN-08，S5c spec §4.6）：按支付发起，退回原渠道；订单状态不变，refunded_fen 累加。"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.mbr import service as mbr
from app.plt.service import audit, events
from app.txn.adapters.pay import RefundRequest, get_provider
from app.txn.models import (
    CONFIRMED,
    PAID,
    REDEEMED,
    REFUND_PENDING,
    REFUND_SUCCEEDED,
    REVERSED,
    SRC_MEMBERSHIP,
    SRC_TOPUP,
    VOUCHER,
    WALLET,
    WECHAT,
    OrderLine,
    Payment,
    Refund,
    SalesOrder,
    VoucherRedemption,
)
from app.txn.schemas import OrderOut, RefundIn, RefundOption, RefundOptionsOut
from app.txn.service.orders import load_order, order_out


def _refundable_order(order: SalesOrder) -> bool:
    return order.status == PAID or order.overpaid


async def _refunded_by_payment(session: AsyncSession, order_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(Refund.payment_id, func.sum(Refund.amount_fen))
        .where(Refund.order_id == order_id, Refund.status.in_((REFUND_PENDING, REFUND_SUCCEEDED)))
        .group_by(Refund.payment_id)
    )
    return {pid: int(total) for pid, total in rows.all()}


async def _payments(session: AsyncSession, order_id: uuid.UUID) -> list[Payment]:
    rows = await session.execute(
        select(Payment)
        .where(Payment.order_id == order_id, Payment.status == CONFIRMED)
        .order_by(Payment.confirmed_at)
    )
    return list(rows.scalars())


async def refund_options(session: AsyncSession, order_id: uuid.UUID) -> RefundOptionsOut:
    order = await load_order(session, order_id)
    done = await _refunded_by_payment(session, order.id)
    out = []
    if _refundable_order(order):
        for p in await _payments(session, order.id):
            left = p.amount_fen - done.get(p.id, 0)
            if left <= 0:
                continue
            suggested, note = left, "这笔支付未退的金额"
            if order.source_type == SRC_MEMBERSHIP:
                try:
                    suggested = min(
                        left, await mbr.membership_refund_quote(session, order.id, left)
                    )
                    note = "按会员卡剩余天数比例"
                except NotFound:
                    pass
            elif order.source_type == SRC_TOPUP and order.bill_to_user_id is not None:
                try:
                    suggested = min(
                        left,
                        await mbr.topup_refund_quote(
                            session, user_id=order.bill_to_user_id, order_id=order.id
                        ),
                    )
                    note = "只退当前剩余本金，赠送金额按比例作废"
                except Conflict:
                    pass
            out.append(
                RefundOption(
                    payment_id=p.id,
                    channel=p.channel,
                    paid_fen=p.amount_fen,
                    refundable_fen=left,
                    suggested_fen=suggested,
                    full_only=p.channel == VOUCHER,
                    note="团购券只能整张撤销" if p.channel == VOUCHER else note,
                )
            )
    return RefundOptionsOut(order_id=order.id, source_type=order.source_type, options=out)


async def refund(
    session: AsyncSession, order_id: uuid.UUID, data: RefundIn, *, actor: Principal
) -> OrderOut:
    order = await load_order(session, order_id, lock=True)
    if not _refundable_order(order):
        raise Conflict("TXN_ORDER_NOT_REFUNDABLE", "只有已付清的订单才能退款")
    payment = (
        await session.execute(
            select(Payment).where(
                Payment.id == data.payment_id,
                Payment.order_id == order.id,
                Payment.status == CONFIRMED,
            )
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFound("TXN_PAYMENT_NOT_FOUND", "这张订单没有这笔支付")
    left = payment.amount_fen - (await _refunded_by_payment(session, order.id)).get(payment.id, 0)
    if data.amount_fen > left:
        raise AppError("TXN_REFUND_TOO_MUCH", f"退款金额不能超过这笔支付未退的 {left} 分")
    if payment.channel == VOUCHER and data.amount_fen != left:
        raise AppError("TXN_REFUND_VOUCHER_FULL_ONLY", "团购券只能整张撤销")
    if data.line_ids:
        ok = set(
            (
                await session.execute(
                    select(OrderLine.id).where(
                        OrderLine.order_id == order.id, OrderLine.id.in_(data.line_ids)
                    )
                )
            ).scalars()
        )
        if ok != set(data.line_ids):
            raise AppError("TXN_REFUND_LINE_INVALID", "退款行不属于这张订单")
    now = clock.now()
    r = Refund(
        id=new_id(),
        store_id=order.store_id,
        order_id=order.id,
        payment_id=payment.id,
        channel=payment.channel,
        amount_fen=data.amount_fen,
        status=REFUND_PENDING,
        line_ids=[str(x) for x in data.line_ids],
        reason=data.reason,
        created_at=now,
        created_by=actor.staff_id,
    )
    session.add(r)
    await session.flush()

    # 先做本地的资金处理（失败则整体回滚），最后才调外部渠道
    if order.source_type == SRC_TOPUP:
        assert order.bill_to_user_id is not None
        await mbr.refund_topup(
            session,
            user_id=order.bill_to_user_id,
            order_id=order.id,
            amount_fen=data.amount_fen,
            refund_id=r.id,
            actor=actor,
        )
    status = REFUND_SUCCEEDED
    if payment.channel == WALLET:
        assert payment.payer_user_id is not None
        await mbr.refund_payment(
            session,
            user_id=payment.payer_user_id,
            payment_id=payment.id,
            amount_fen=data.amount_fen,
            refund_id=r.id,
            actor=actor,
        )
    elif payment.channel == VOUCHER:
        red = (
            await session.execute(
                select(VoucherRedemption)
                .where(VoucherRedemption.payment_id == payment.id)
                .with_for_update()
            )
        ).scalar_one()
        if red.status == REDEEMED:
            red.status, red.reversed_at = REVERSED, now
            await session.flush()
            await events.publish(
                session,
                "VOUCHER_REVERSED",
                {"redemption_id": str(red.id), "order_id": str(order.id), "refund_id": str(r.id)},
                entity_refs={"order_id": str(order.id)},
                actor=actor,
            )
    elif payment.channel == WECHAT:
        result = get_provider().refund(
            RefundRequest(
                refund_id=str(r.id),
                payment_id=str(payment.id),
                provider_txn_id=payment.provider_txn_id,
                amount_fen=data.amount_fen,
                total_fen=payment.amount_fen,
            )
        )
        if result.status == "FAILED":
            raise Conflict("TXN_REFUND_FAILED", "微信退款失败，请稍后重试")
        status = result.status
        r.provider_refund_id = result.provider_refund_id
    r.status = status
    if status == REFUND_SUCCEEDED:
        r.completed_at = now
        order.refunded_fen += data.amount_fen
        order.version += 1
    await session.flush()
    if order.source_type == SRC_MEMBERSHIP:
        try:
            await mbr.refund_membership(session, order.id, reason=data.reason, actor=actor)
        except NotFound:
            pass  # 作废后多收的会员卡订单没有开通会员卡
    await events.publish(
        session,
        "REFUND_ISSUED",
        {
            "refund_id": str(r.id),
            "order_id": str(order.id),
            "payment_id": str(payment.id),
            "channel": payment.channel,
            "amount_fen": data.amount_fen,
            "status": status,
        },
        entity_refs={"order_id": str(order.id)},
        entity_key=f"order:{order.id}",
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.refund",
        target_type="sales_order",
        target_id=order.id,
        after={
            "refund_id": str(r.id),
            "payment_id": str(payment.id),
            "channel": payment.channel,
            "amount_fen": data.amount_fen,
            "status": status,
        },
        reason=data.reason,
    )
    return await order_out(session, order)
