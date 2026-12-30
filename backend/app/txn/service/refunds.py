"""退款（TXN-08，S5c spec §4.6）：按支付发起，退回原渠道；订单状态不变，refunded_fen 累加。
储值付款人已注销时退不回储值，由店员线下退本金并登记，渠道记实际退出去的（S42）。

线上退款先记为处理中并提交，提交后才调支付平台（S32 §3）：平台退了钱，本地一定有记录。
平台可能先受理、稍后才有结果（S28e §4），由 sweep_pending 查到最后结果。
"""

import asyncio
import logging
import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork, on_commit
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr import service as mbr
from app.plt.service import audit, events
from app.txn.adapters.pay import RefundRequest, RefundResult, get_provider
from app.txn.models import (
    CONFIRMED,
    OFFLINE_CHANNELS,
    PAID,
    REDEEMED,
    REFUND_FAILED,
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
from app.txn.service.orders import load_order, mark_paid, order_out

logger = logging.getLogger(__name__)

SYSTEM = Principal(actor_type="SYSTEM", actor_id="refund-sweep")
SWEEP_BATCH = 50
SUBMIT_GRACE = timedelta(minutes=2)  # 刚发起的由 _submit 处理，定时任务先不碰
FRESH = timedelta(hours=1)  # 发起不到 1 小时的每分钟查一次
SLOW_EVERY = timedelta(minutes=30)  # 更早的隔 30 分钟查一次


def _refundable_order(order: SalesOrder) -> bool:
    return order.status == PAID or order.overpaid


def _uncredited_topup(order: SalesOrder) -> bool:
    # 付清和储值入账在同一事务。已付清后再多收的订单仍按正常充值处理。
    return (
        order.source_type == SRC_TOPUP
        and order.overpaid
        and order.status != PAID
        and order.paid_at is None
    )


UNPAID_TOPUP_NOTE = "充值未入账，请逐笔原路全退后重新充值"
CLOSE_NOTE = "只退多收的部分，退完后订单按付清处理"
EXCESS_NOTE = "先退多收的部分，不影响已到账的储值、会员卡和积分"


async def _excess_left(session: AsyncSession, order: SalesOrder) -> int:
    """多收的钱里还能发起退款的部分：处理中的也算已用掉，失败的重新算进来。"""
    if not order.overpaid:
        return 0
    used = await session.scalar(
        select(func.coalesce(func.sum(Refund.overpaid_fen), 0)).where(
            Refund.order_id == order.id,
            Refund.status.in_((REFUND_PENDING, REFUND_SUCCEEDED)),
        )
    )
    return max(order.overcollected_fen - int(used or 0), 0)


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


async def _offline_left(session: AsyncSession, payment: Payment) -> int:
    """储值付款人已注销，这笔还能线下退多少：没退回的本金 − 已登记的线下退款。赠送不折现。"""
    done = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_fen), 0)).where(
            Refund.payment_id == payment.id,
            Refund.channel.in_(OFFLINE_CHANNELS),
            Refund.status == REFUND_SUCCEEDED,
        )
    )
    return await mbr.payment_principal_left(session, payment.id) - int(done or 0)


async def refund_options(session: AsyncSession, order_id: uuid.UUID) -> RefundOptionsOut:
    order = await load_order(session, order_id)
    done = await _refunded_by_payment(session, order.id)
    out = []
    excess = await _excess_left(session, order)
    if _refundable_order(order):
        pays = await _payments(session, order.id)
        gone = await iam.deleted_user_ids(
            session, [p.payer_user_id for p in pays if p.payer_user_id and p.channel == WALLET]
        )
        for p in pays:
            left = p.amount_fen - done.get(p.id, 0)
            offline = p.channel == WALLET and p.payer_user_id in gone
            if offline:
                left = min(left, await _offline_left(session, p))
            if order.awaiting_excess_refund:
                if p.channel == VOUCHER and left > excess:
                    continue  # 只能整张撤销，会退过头
                left = min(left, excess)
            if left <= 0:
                continue
            suggested, note = left, "这笔支付未退的本金" if offline else "这笔支付未退的金额"
            if order.awaiting_excess_refund:
                note = CLOSE_NOTE
            elif order.status == PAID and excess > 0:
                suggested, note = left if p.channel == VOUCHER else min(left, excess), EXCESS_NOTE
            elif order.source_type == SRC_MEMBERSHIP:
                try:
                    suggested = min(
                        left, await mbr.membership_refund_quote(session, order.id, left)
                    )
                    note = "按会员卡剩余天数比例"
                except NotFound:
                    pass
            elif _uncredited_topup(order):
                note = UNPAID_TOPUP_NOTE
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
                    full_only=p.channel == VOUCHER or _uncredited_topup(order),
                    offline_only=offline,
                    note="团购券只能整张撤销" if p.channel == VOUCHER else note,
                )
            )
    return RefundOptionsOut(
        order_id=order.id, source_type=order.source_type, excess_fen=excess, options=out
    )


async def refund(
    session: AsyncSession, order_id: uuid.UUID, data: RefundIn, *, actor: Principal
) -> uuid.UUID:
    """记录退款并做本地的资金处理，返回退款编号。线上退款在事务提交后才向平台申请，
    结果用 outcome() 取；事务回滚则不会申请。
    """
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
    offline = False
    for uid in {order.bill_to_user_id, payment.payer_user_id} - {None}:
        # 退款有结果前不能注销。已注销的只有储值退不回去：钱会进没有主人的账号（S39 spec §3）
        alive = await iam.hold_user(session, uid)
        if not alive and payment.channel == WALLET and uid == payment.payer_user_id:
            offline = True
    if offline and data.offline_channel is None:
        raise Conflict(
            "TXN_REFUND_USER_DELETED",
            "付款人已注销账号，不能退回储值，请线下退款给付款人，并选择退款方式登记",
        )
    if not offline and data.offline_channel is not None:
        raise Conflict("TXN_REFUND_OFFLINE_NOT_ALLOWED", "这笔支付要退回原来的支付方式")
    channel = data.offline_channel if offline and data.offline_channel else payment.channel
    left = payment.amount_fen - (await _refunded_by_payment(session, order.id)).get(payment.id, 0)
    if offline:
        left = min(left, await _offline_left(session, payment))
    if data.amount_fen > left:
        raise AppError("TXN_REFUND_TOO_MUCH", f"退款金额不能超过这笔支付未退的 {left} 分")
    excess = await _excess_left(session, order)
    if data.expected_excess_fen is not None and data.expected_excess_fen != excess:
        # 两人先后退同一笔多收：后一笔不能悄悄变成正常退款
        raise Conflict(
            "TXN_REFUND_CHANGED", "这张订单的退款或收款刚有变化，请重新打开退款，核对金额后再退"
        )
    if order.awaiting_excess_refund and data.amount_fen > excess:
        raise AppError(
            "TXN_REFUND_EXCESS_ONLY",
            f"订单还没付清，只能退多收的 {excess} 分；退完按付清处理后，再办理其他退款",
        )
    if _uncredited_topup(order) and data.amount_fen != left:
        raise AppError("TXN_TOPUP_FULL_ONLY", UNPAID_TOPUP_NOTE)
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
        channel=channel,
        amount_fen=data.amount_fen,
        overpaid_fen=min(data.amount_fen, excess),
        status=REFUND_PENDING,
        line_ids=[str(x) for x in data.line_ids],
        reason=data.reason,
        created_at=now,
        created_by=actor.staff_id,
    )
    session.add(r)
    await session.flush()

    # 本地的资金处理，失败则整体回滚
    credited = r.amount_fen - r.overpaid_fen  # 退多收的钱不扣储值（S51）
    if order.source_type == SRC_TOPUP and not _uncredited_topup(order) and credited > 0:
        assert order.bill_to_user_id is not None
        await mbr.refund_topup(
            session,
            user_id=order.bill_to_user_id,
            order_id=order.id,
            amount_fen=credited,
            refund_id=r.id,
            actor=actor,
        )
    status = REFUND_SUCCEEDED
    if channel == WALLET:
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
        status = REFUND_PENDING
        refund_id = r.id
        on_commit(session, lambda: _submit(refund_id, actor))
    if status == REFUND_SUCCEEDED:
        await _succeed(session, order, r, actor=actor)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="txn.refund",
        target_type="sales_order",
        target_id=order.id,
        after={
            "refund_id": str(r.id),
            "payment_id": str(payment.id),
            "channel": channel,
            "paid_channel": payment.channel,
            "amount_fen": data.amount_fen,
            "overpaid_fen": r.overpaid_fen,
            "status": status,
        },
        reason=data.reason,
    )
    return r.id


async def outcome(refund_id: uuid.UUID) -> OrderOut:
    """提交后取这笔退款的最新结果；平台明确拒绝时报错。"""
    async with UnitOfWork() as session:
        r = await session.get(Refund, refund_id)
        if r is None:
            raise NotFound("TXN_REFUND_NOT_FOUND", "退款不存在")
        if r.status == REFUND_FAILED:
            raise Conflict("TXN_REFUND_FAILED", "微信退款失败，请稍后重试")
        return await order_out(session, await load_order(session, r.order_id))


def _request(r: Refund, payment: Payment) -> RefundRequest:
    return RefundRequest(
        refund_id=str(r.id),
        payment_id=str(payment.id),
        provider_txn_id=payment.provider_txn_id,
        amount_fen=r.amount_fen,
        total_fen=payment.amount_fen,
    )


async def _submit(refund_id: uuid.UUID, actor: Principal) -> None:
    """事务提交后向平台申请退款。不抛异常：退款已经记录，结果不明（超时、报错）就保持处理中，
    由定时任务用同一个编号接着查，不能当成没退。
    """
    try:
        async with UnitOfWork() as own:
            row = (
                await own.execute(
                    select(Refund, Payment)
                    .join(Payment, Payment.id == Refund.payment_id)
                    .where(Refund.id == refund_id, Refund.status == REFUND_PENDING)
                )
            ).one_or_none()
        if row is None:
            return  # 所在的保存点回滚了，或定时任务已经处理完
        try:
            result = await asyncio.to_thread(get_provider().refund, _request(*row))
        except NotImplementedError:
            result = RefundResult(REFUND_FAILED, None)  # 没有配置支付平台：请求没有发出去
        async with UnitOfWork() as own:
            await settle_pending(own, refund_id, result, actor=actor)
    except Exception:  # noqa: BLE001 — 可能已经受理，由定时任务查
        logger.exception("申请退款结果不明，按处理中", extra={"refund_id": str(refund_id)})


async def _succeed(
    session: AsyncSession, order: SalesOrder, r: Refund, *, actor: Principal
) -> None:
    """退款成功：计入订单已退金额，终止会员卡，发布事件；多收退完的订单按付清关单。
    调用方已锁住订单。"""
    r.status, r.completed_at = REFUND_SUCCEEDED, clock.now()
    order.refunded_fen += r.amount_fen
    order.overpaid_refunded_fen += r.overpaid_fen
    order.version += 1
    await session.flush()
    if order.source_type == SRC_MEMBERSHIP and r.amount_fen > r.overpaid_fen:
        try:
            await mbr.refund_membership(session, order.id, reason=r.reason, actor=actor)
        except NotFound:
            pass  # 作废后多收的会员卡订单没有开通会员卡
    await _publish(session, "REFUND_ISSUED", r, actor)
    if order.awaiting_excess_refund and order.paid_fen - order.refunded_fen == order.total_fen:
        await mark_paid(session, order, actor=actor)


async def _fail(session: AsyncSession, order: SalesOrder, r: Refund) -> None:
    """处理中的退款最后没有退成：释放可退金额，恢复发起时扣掉的储值，报异常。"""
    r.status, r.completed_at = REFUND_FAILED, clock.now()
    await session.flush()
    if order.source_type == SRC_TOPUP and not _uncredited_topup(order):
        assert order.bill_to_user_id is not None
        await mbr.restore_topup_refund(
            session, user_id=order.bill_to_user_id, refund_id=r.id, actor=SYSTEM
        )
    await _publish(session, "REFUND_FAILED", r, SYSTEM)


async def _publish(session: AsyncSession, type_: str, r: Refund, actor: Principal) -> None:
    await events.publish(
        session,
        type_,
        {
            "refund_id": str(r.id),
            "order_id": str(r.order_id),
            "payment_id": str(r.payment_id),
            "channel": r.channel,
            "amount_fen": r.amount_fen,
            "overpaid_fen": r.overpaid_fen,
            "status": r.status,
        },
        entity_refs={"order_id": str(r.order_id)},
        entity_key=f"order:{r.order_id}",
        actor=actor,
        store_id=r.store_id,
    )


async def _ask(req: RefundRequest) -> RefundResult:
    """查询结果；平台没有这笔（当时没有送到）就用同一个编号重新提交。"""
    provider = get_provider()
    result = await asyncio.to_thread(provider.query_refund, req.refund_id)
    return result or await asyncio.to_thread(provider.refund, req)


async def settle_pending(
    session: AsyncSession, refund_id: uuid.UUID, result: RefundResult, *, actor: Principal = SYSTEM
) -> None:
    """按平台给出的结果处理一笔处理中的退款。先锁订单再锁退款；已有结果的不再处理。"""
    order_id = await session.scalar(select(Refund.order_id).where(Refund.id == refund_id))
    if order_id is None:
        return
    order = await load_order(session, order_id, lock=True)
    r = (
        await session.execute(
            select(Refund).where(Refund.id == refund_id).with_for_update(),
            execution_options={"populate_existing": True},
        )
    ).scalar_one()
    if r.status != REFUND_PENDING:
        if r.status == REFUND_FAILED and result.status == REFUND_SUCCEEDED:
            # 本地已按失败恢复了可退金额，平台却说退成了：不能自动改账，要人工核对
            logger.error("退款本地失败、平台成功，需人工核对", extra={"refund_id": str(refund_id)})
        return
    r.provider_refund_id = result.provider_refund_id or r.provider_refund_id
    if result.status == REFUND_SUCCEEDED:
        await _succeed(session, order, r, actor=actor)
    elif result.status == REFUND_FAILED:
        await _fail(session, order, r)
    await session.flush()


async def sweep_pending(session: AsyncSession) -> int:
    """定时任务：查处理中退款的结果。每笔单独一个事务，返回查询成功的笔数。

    先记查询时间再问平台：平台一直报错的退款不会挡住后面的，也不会每分钟都查。
    """
    now = clock.now()
    rows = (
        await session.execute(
            select(Refund, Payment)
            .join(Payment, Payment.id == Refund.payment_id)
            .where(
                Refund.store_id == current_store_id(),
                Refund.status == REFUND_PENDING,
                Refund.created_at <= now - SUBMIT_GRACE,
                or_(
                    Refund.checked_at.is_(None),
                    Refund.created_at > now - FRESH,
                    Refund.checked_at <= now - SLOW_EVERY,
                ),
            )
            .order_by(Refund.checked_at.nulls_first(), Refund.created_at)
            .limit(SWEEP_BATCH)
        )
    ).all()
    done = 0
    for req in [_request(r, p) for r, p in rows]:
        refund_id = uuid.UUID(req.refund_id)
        try:
            async with UnitOfWork() as own:
                claimed = await own.scalar(
                    update(Refund)
                    .where(Refund.id == refund_id, Refund.status == REFUND_PENDING)
                    .values(checked_at=now)
                    .returning(Refund.id)
                )
            if claimed is None:
                continue  # 读出列表之后已经有了结果，不能再向平台提交
            result = await _ask(req)
            async with UnitOfWork() as own:
                await settle_pending(own, refund_id, result)
            done += 1
        except Exception:  # noqa: BLE001 — 一笔出错不影响其他，下次再试
            logger.exception("查询退款结果失败", extra={"refund_id": req.refund_id})
    return done
