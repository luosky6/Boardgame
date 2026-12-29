"""会员卡、充值订单与储值支付（S5b spec §4.3、§4.6）。"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden
from app.core.ids import new_id
from app.iam import service as iam
from app.mbr import service as mbr
from app.plt.service import audit
from app.str import service as str_service
from app.txn.models import (
    CONFIRMED,
    LINE_MEMBERSHIP,
    LINE_TOPUP,
    LINE_WALLET_DISCOUNT,
    QUOTED,
    SRC_MEMBERSHIP,
    SRC_TOPUP,
    WALLET,
    OrderLine,
    Payment,
    SalesOrder,
)
from app.txn.schemas import OrderOut, WalletPayIn
from app.txn.service.orders import (
    _create_order,
    _Line,
    _mark_paid,
    apply_payment,
    discountable_fen,
    ensure_payable,
    has_initiated_payment,
    load_order,
    order_out,
    wallet_cap,
    wallet_price,
)


def _buyer(actor: Principal, user_id: uuid.UUID | None) -> uuid.UUID:
    """顾客为自己下单；替别人下单（店员代下）需要 txn.payment.offline。"""
    if user_id is None or user_id == actor.user_id:
        assert actor.user_id is not None
        return actor.user_id
    if not actor.has("txn.payment.offline"):
        raise Forbidden("CORE_PERMISSION_DENIED", "只有店员可以替顾客下单")
    return user_id


async def _expires_at(session: AsyncSession) -> datetime:
    store = await str_service.get_store(session)
    return clock.now() + timedelta(minutes=store.quote_hold_minutes)


async def create_membership_order(
    session: AsyncSession, product_id: uuid.UUID, *, user_id: uuid.UUID | None, actor: Principal
) -> OrderOut:
    buyer = _buyer(actor, user_id)
    await iam.require_user(session, buyer)
    plan = await mbr.prepare_purchase(session, buyer, product_id)
    order = await _create_order(
        session,
        lines=[
            _Line(
                LINE_MEMBERSHIP,
                plan.price_fen,
                f"会员卡：{plan.name}",
                "PRODUCT",
                plan.product_id,
                snapshot={
                    "product_id": str(plan.product_id),
                    "benefit_version_id": str(plan.benefit_version_id),
                    "name": plan.name,
                },
                desc_code="MEMBERSHIP_CARD",
                desc_params={"plan": plan.name},
            )
        ],
        source_type=SRC_MEMBERSHIP,
        source_id=plan.product_id,
        status=QUOTED,
        bill_to_user_id=buyer,
        actor=actor,
        expires_at=await _expires_at(session),
    )
    if order.total_fen == 0:
        await _mark_paid(session, order, actor=actor)
    return await order_out(session, order)


async def create_topup_order(
    session: AsyncSession, amount_fen: int, *, user_id: uuid.UUID | None, actor: Principal
) -> OrderOut:
    buyer = _buyer(actor, user_id)
    await iam.require_user(session, buyer)
    plan = await mbr.prepare_topup(session, amount_fen)
    desc = f"储值充值 ¥{plan.principal_fen // 100}"
    if plan.bonus_fen:
        desc += f"（赠送 ¥{plan.bonus_fen / 100:g}）"
    order = await _create_order(
        session,
        lines=[
            _Line(
                LINE_TOPUP,
                plan.principal_fen,
                desc,
                snapshot={"principal_fen": plan.principal_fen, "bonus_fen": plan.bonus_fen},
                desc_code="TOPUP",
                desc_params={"principal_fen": plan.principal_fen, "bonus_fen": plan.bonus_fen},
            )
        ],
        source_type=SRC_TOPUP,
        source_id=buyer,
        status=QUOTED,
        bill_to_user_id=buyer,
        actor=actor,
        expires_at=await _expires_at(session),
    )
    return await order_out(session, order)


# ---------- 储值支付 ----------


async def pay_with_wallet(
    session: AsyncSession, order_id: uuid.UUID, *, payer_user_id: uuid.UUID, actor: Principal
) -> SalesOrder:
    """储值支付：锁订单 → MBR 锁账户、算折扣、扣款 → 折扣行、WALLET 支付、分摊（spec §4.6）。"""
    order = await load_order(session, order_id, lock=True)
    ensure_payable(order)
    if order.source_type == SRC_TOPUP:
        raise Conflict("TXN_WALLET_NOT_ALLOWED", "充值订单不能用储值支付")
    if await has_initiated_payment(session, order.id):
        raise Conflict("TXN_PAYMENT_IN_PROGRESS", "订单正在手机上支付，请等支付结束后再试")
    due = order.total_fen - order.paid_fen
    if due <= 0:
        raise Conflict("TXN_ORDER_NOT_PAYABLE", "订单已付清")
    cap = await wallet_cap(session, order)
    if cap <= 0:
        raise Conflict("TXN_WALLET_NOT_ALLOWED", "这张订单剩下的商品不能用储值支付")
    e = await discountable_fen(session, order)
    payment_id = new_id()
    debit = await mbr.pay(
        session,
        user_id=payer_user_id,
        discountable_fen=e,
        plain_fen=cap - e,
        payment_id=payment_id,
        actor=actor,
    )
    plan = debit.plan
    now = clock.now()
    if plan.discount_fen > 0:
        seq = await session.scalar(
            select(func.max(OrderLine.seq)).where(OrderLine.order_id == order.id)
        )
        pct = (await mbr.get_settings(session)).pay_discount_pct
        session.add(
            OrderLine(
                id=new_id(),
                order_id=order.id,
                seq=(seq or 0) + 1,
                kind=LINE_WALLET_DISCOUNT,
                ref_type="PAYMENT",
                ref_id=payment_id,
                description=f"储值支付折扣（{pct}%）",
                desc_code="WALLET_PAY_DISCOUNT",
                desc_params={"pct": pct},
                amount_fen=-plan.discount_fen,
                snapshot={"pct": pct, "covered_fen": plan.covered_discountable_fen},
                created_at=now,
                created_by=actor.staff_id,
            )
        )
        order.adjust_fen -= plan.discount_fen
        order.total_fen -= plan.discount_fen
    payment = Payment(
        id=payment_id,
        store_id=order.store_id,
        order_id=order.id,
        channel=WALLET,
        amount_fen=plan.debit_fen,
        status=CONFIRMED,
        payer_user_id=payer_user_id,
        recorded_by=actor.staff_id,
        created_at=now,
        confirmed_at=now,
    )
    session.add(payment)
    await session.flush()
    await apply_payment(session, order, payment, actor=actor)
    if actor.is_staff:
        await audit.record(
            session,
            actor=actor,
            action="txn.payment.wallet",
            target_type="sales_order",
            target_id=order.id,
            after={
                "payment_id": str(payment.id),
                "amount_fen": plan.debit_fen,
                "discount_fen": plan.discount_fen,
            },
        )
    return order


async def staff_wallet_pay(
    session: AsyncSession, order_id: uuid.UUID, data: WalletPayIn, *, actor: Principal
) -> OrderOut:
    """店员扫顾客动态会员码扣储值（硬性规则 7：扫码只识别身份，扣款由店员点确认触发）。"""
    user = await iam.consume_code(session, data.text)
    if data.expected_fen is not None:
        # 店员确认时看到的储值价和现在不同，就不扣（S45）
        order = await load_order(session, order_id, lock=True)
        if (await wallet_price(session, order))[1] != data.expected_fen:
            raise Conflict("TXN_ORDER_CHANGED", "订单金额已经变了，请核对新的金额再扣")
    order = await pay_with_wallet(session, order_id, payer_user_id=user.id, actor=actor)
    return await order_out(session, order)
