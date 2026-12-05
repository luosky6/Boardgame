"""订单：报价、作废、欠款、坏账、改价、线下收款、付清（S5a spec §4.3~§4.6）。

并发：对订单的写操作都先锁住订单行（FOR UPDATE），已付金额只在锁内累加。
订单行只追加；改价是单独的 ADJUSTMENT 行，不改原来的行（billing-rules §7）。
"""

import uuid
from datetime import date, datetime, timedelta
from fractions import Fraction

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.money import round_half_up
from app.core.store import current_store_id
from app.core.tokens import new_token
from app.plt.service import audit, events
from app.str import service as str_service
from app.txn.models import (
    CONFIRMED,
    INITIATED,
    LINE_ADJUSTMENT,
    LINE_SEAT_TIME,
    OUTSTANDING,
    PAID,
    PAYABLE,
    QUOTED,
    SRC_CHECKOUT,
    SRC_SEAT_DEBT,
    SRC_WRITE_OFF,
    VOIDED,
    WRITTEN_OFF,
    OrderLine,
    Payment,
    PaymentAllocation,
    SalesOrder,
)
from app.txn.pricing import PricingError, Segment, day_type_of, seat_fee
from app.txn.schemas import (
    AdjustIn,
    OfflinePaymentIn,
    OrderBrief,
    OrderLineOut,
    OrderOut,
    PaymentOut,
    SeatQuoteItem,
)
from app.txn.service import pricing as pricing_service


def entity_key(order_id: uuid.UUID) -> str:
    return f"order:{order_id}"


async def publish(
    session: AsyncSession,
    order: SalesOrder,
    type_: str,
    payload: dict[str, object],
    *,
    actor: Principal,
) -> None:
    await events.publish(
        session,
        type_,
        {"order_id": str(order.id), **payload},
        entity_refs={"order_id": str(order.id), "source_id": str(order.source_id)},
        entity_key=entity_key(order.id),
        actor=actor,
    )


# ---------- 读取 ----------


def is_expired(order: SalesOrder, now: datetime | None = None) -> bool:
    """报价过期：QUOTED、没有任何付款、过了保留时间。

    已有部分付款的订单不再过期（state-machines §6）。
    """
    return (
        order.status == QUOTED
        and order.paid_fen == 0
        and order.quote_expires_at is not None
        and order.quote_expires_at <= (now or clock.now())
    )


async def load_order(
    session: AsyncSession, order_id: uuid.UUID, *, lock: bool = False
) -> SalesOrder:
    stmt = select(SalesOrder).where(
        SalesOrder.id == order_id, SalesOrder.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    order = (await session.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise NotFound("TXN_ORDER_NOT_FOUND", "订单不存在")
    return order


async def has_initiated_payment(session: AsyncSession, order_id: uuid.UUID) -> bool:
    return bool(
        await session.scalar(
            select(exists().where(Payment.order_id == order_id, Payment.status == INITIATED))
        )
    )


def pay_url(pay_code: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/p/{pay_code}"


async def order_out(session: AsyncSession, order: SalesOrder) -> OrderOut:
    lines = (
        await session.execute(
            select(OrderLine).where(OrderLine.order_id == order.id).order_by(OrderLine.seq)
        )
    ).scalars()
    payments = (
        await session.execute(
            select(Payment)
            .where(Payment.order_id == order.id, Payment.status == CONFIRMED)
            .order_by(Payment.confirmed_at)
        )
    ).scalars()
    now = clock.now()
    return OrderOut(
        id=order.id,
        code=order.code,
        pay_code=order.pay_code,
        pay_url=pay_url(order.pay_code),
        business_day=order.business_day,
        bill_to_user_id=order.bill_to_user_id,
        source_type=order.source_type,
        source_id=order.source_id,
        status=order.status,
        subtotal_fen=order.subtotal_fen,
        adjust_fen=order.adjust_fen,
        total_fen=order.total_fen,
        paid_fen=order.paid_fen,
        due_fen=max(order.total_fen - order.paid_fen, 0) if order.status in PAYABLE else 0,
        quote_expires_at=order.quote_expires_at,
        expired=is_expired(order, now),
        overpaid=order.overpaid,
        payment_in_progress=await has_initiated_payment(session, order.id),
        created_at=order.created_at,
        paid_at=order.paid_at,
        lines=[OrderLineOut.model_validate(x) for x in lines],
        payments=[PaymentOut.model_validate(p) for p in payments],
        server_time=now,
    )


async def get_order(session: AsyncSession, order_id: uuid.UUID) -> OrderOut:
    return await order_out(session, await load_order(session, order_id))


async def list_orders(
    session: AsyncSession,
    *,
    business_day: date | None = None,
    status: str | None = None,
    before: datetime | None = None,
    limit: int = 50,
) -> list[OrderBrief]:
    stmt = select(SalesOrder).where(SalesOrder.store_id == current_store_id())
    if business_day is not None:
        stmt = stmt.where(SalesOrder.business_day == business_day)
    if status is not None:
        stmt = stmt.where(SalesOrder.status == status)
    if before is not None:
        stmt = stmt.where(SalesOrder.created_at < before)
    rows = await session.execute(stmt.order_by(SalesOrder.created_at.desc()).limit(limit))
    return [OrderBrief.model_validate(o) for o in rows.scalars()]


async def has_outstanding_debt(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """是否有欠款（R18：绑定玩家前、预约和拼团前校验）。"""
    return bool(
        await session.scalar(
            select(
                exists().where(
                    SalesOrder.bill_to_user_id == user_id, SalesOrder.status == OUTSTANDING
                )
            )
        )
    )


async def list_debts(session: AsyncSession, user_id: uuid.UUID) -> list[OrderBrief]:
    rows = await session.execute(
        select(SalesOrder)
        .where(SalesOrder.bill_to_user_id == user_id, SalesOrder.status == OUTSTANDING)
        .order_by(SalesOrder.created_at)
    )
    return [OrderBrief.model_validate(o) for o in rows.scalars()]


# ---------- 计价 ----------


async def _next_code(session: AsyncSession, day: date) -> str:
    store = current_store_id()
    await session.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"txn.order_code:{store}:{day}")))
    )
    count = await session.scalar(
        select(func.count())
        .select_from(SalesOrder)
        .where(SalesOrder.store_id == store, SalesOrder.business_day == day)
    )
    return f"O{day:%Y%m%d}-{(count or 0) + 1:04d}"


async def _price_item(
    session: AsyncSession, item: SeatQuoteItem, type_cache: dict[uuid.UUID, str]
) -> tuple[uuid.UUID, dict[str, object], int, int, str]:
    """一个玩家的时长费：返回（价格版本、快照、计费分钟、金额、描述）。"""
    if not item.segments:
        raise AppError("TXN_NO_SEGMENTS", "玩家没有计费时段")
    start = item.segments[0].start
    found = await pricing_service.version_at(session, start)
    if found is None:
        raise Conflict("TXN_NO_PRICING", "当前没有生效的价格版本，请店长先在后台发布价格")
    version_id, config = found
    day = await str_service.business_day(session, start)
    holidays = await pricing_service.holidays_between(session, day, day)
    hours = await str_service.business_hours_on(session, day)
    segs = []
    for s in item.segments:
        if s.table_id not in type_cache:
            type_cache[s.table_id] = str(
                (await str_service.get_table(session, s.table_id)).table_type_id
            )
        segs.append(Segment(type_cache[s.table_id], s.start, s.end))
    try:
        fee = seat_fee(
            segs,
            config=config,
            day_type=day_type_of(day, holidays),
            close_at=hours[1] if hours else None,
        )
    except PricingError as e:
        raise Conflict("TXN_NO_PRICING", e.message) from e
    snapshot = {
        "pricing_version_id": str(version_id),
        "business_day": day.isoformat(),
        "started_at": start.isoformat(),
        "ended_at": item.segments[-1].end.isoformat(),
        **fee.snapshot(),
    }
    minutes = fee.billed_minutes + fee.overtime_minutes
    desc = f"{item.label} 时长费 {minutes} 分钟"
    return version_id, snapshot, minutes, fee.amount_fen, desc


async def _create_order(
    session: AsyncSession,
    *,
    items: list[SeatQuoteItem],
    source_type: str,
    source_id: uuid.UUID,
    status: str,
    bill_to_user_id: uuid.UUID | None,
    actor: Principal,
    expires_at: datetime | None = None,
) -> SalesOrder:
    now = clock.now()
    day = await str_service.business_day(session, now)
    type_cache: dict[uuid.UUID, str] = {}
    priced = [await _price_item(session, it, type_cache) for it in items]
    subtotal = sum(p[3] for p in priced)
    order = SalesOrder(
        id=new_id(),
        store_id=current_store_id(),
        code=await _next_code(session, day),
        pay_code=new_token(16),
        business_day=day,
        bill_to_user_id=bill_to_user_id,
        source_type=source_type,
        source_id=source_id,
        status=status,
        subtotal_fen=subtotal,
        adjust_fen=0,
        total_fen=subtotal,
        paid_fen=0,
        pricing_version_ids=sorted({str(p[0]) for p in priced}),
        quote_expires_at=expires_at,
        created_at=now,
        created_by=actor.staff_id,
    )
    session.add(order)
    await session.flush()
    for i, (it, (_, snapshot, minutes, amount, desc)) in enumerate(zip(items, priced, strict=True)):
        session.add(
            OrderLine(
                id=new_id(),
                order_id=order.id,
                seq=i + 1,
                kind=LINE_SEAT_TIME,
                ref_type="SEAT",
                ref_id=it.seat_id,
                description=desc,
                minutes=minutes,
                amount_fen=amount,
                snapshot=snapshot,
                created_at=now,
                created_by=actor.staff_id,
            )
        )
    await session.flush()
    await publish(
        session,
        order,
        "QUOTE_CREATED",
        {
            "source_type": source_type,
            "source_id": str(source_id),
            "status": status,
            "total_fen": order.total_fen,
            "seat_ids": [str(it.seat_id) for it in items],
        },
        actor=actor,
    )
    return order


async def quote(
    session: AsyncSession, *, checkout_id: uuid.UUID, items: list[SeatQuoteItem], actor: Principal
) -> OrderOut:
    """结账报价：一张结账单一张订单，每个玩家一行（R33）。保留时间取门店设置（R12）。"""
    store = await str_service.get_store(session)
    order = await _create_order(
        session,
        items=items,
        source_type=SRC_CHECKOUT,
        source_id=checkout_id,
        status=QUOTED,
        bill_to_user_id=None,
        actor=actor,
        expires_at=clock.now() + timedelta(minutes=store.quote_hold_minutes),
    )
    if order.total_fen == 0:
        await _mark_paid(session, order, actor=actor)
    return await order_out(session, order)


async def void_order(
    session: AsyncSession, order_id: uuid.UUID, *, actor: Principal, reason: str
) -> None:
    """作废报价（取消结账、过期重报）。有付款或有进行中的线上支付时不能作废。"""
    order = await load_order(session, order_id, lock=True)
    if order.status != QUOTED:
        raise Conflict("TXN_ORDER_NOT_PAYABLE", "订单已结束，不能作废")
    if order.paid_fen > 0 or await has_initiated_payment(session, order.id):
        raise Conflict("TXN_ORDER_HAS_PAYMENT", "订单已有付款或正在支付，不能取消")
    order.status = VOIDED
    order.voided_at = clock.now()
    order.version += 1
    await session.flush()
    await publish(session, order, "ORDER_VOIDED", {"reason": reason}, actor=actor)


async def create_debt_orders(
    session: AsyncSession, *, items: list[SeatQuoteItem], actor: Principal
) -> list[OrderOut]:
    """代结账转欠款（R17）：每个玩家一张 OUTSTANDING 订单，欠款人 = 玩家绑定的用户。"""
    out = []
    for it in items:
        if it.user_id is None:
            raise AppError("TXN_DEBT_NEEDS_USER", "未绑定的玩家不能转欠款")
        order = await _create_order(
            session,
            items=[it],
            source_type=SRC_SEAT_DEBT,
            source_id=it.seat_id,
            status=OUTSTANDING,
            bill_to_user_id=it.user_id,
            actor=actor,
        )
        if order.total_fen == 0:
            await _mark_paid(session, order, actor=actor)
        out.append(await order_out(session, order))
    return out


async def create_write_off_orders(
    session: AsyncSession, *, items: list[SeatQuoteItem], actor: Principal
) -> list[OrderOut]:
    """登记坏账（R34）：每个玩家一张 WRITTEN_OFF 订单，不计入收入。"""
    out = []
    for it in items:
        order = await _create_order(
            session,
            items=[it],
            source_type=SRC_WRITE_OFF,
            source_id=it.seat_id,
            status=WRITTEN_OFF,
            bill_to_user_id=None,
            actor=actor,
        )
        out.append(await order_out(session, order))
    return out


# ---------- 付款 ----------


async def _mark_paid(session: AsyncSession, order: SalesOrder, *, actor: Principal) -> None:
    order.status = PAID
    order.paid_at = clock.now()
    order.version += 1
    await session.flush()
    await publish(
        session,
        order,
        "ORDER_PAID",
        {
            "source_type": order.source_type,
            "source_id": str(order.source_id),
            "bill_to_user_id": str(order.bill_to_user_id) if order.bill_to_user_id else None,
            "total_fen": order.total_fen,
        },
        actor=actor,
    )


async def apply_payment(
    session: AsyncSession, order: SalesOrder, payment: Payment, *, actor: Principal
) -> None:
    """把一笔已确认的支付分摊到订单（订单行已锁）。作废后又收到的钱标记为多收，不丢。"""
    session.add(
        PaymentAllocation(
            id=new_id(),
            payment_id=payment.id,
            order_id=order.id,
            amount_fen=payment.amount_fen,
            created_at=clock.now(),
        )
    )
    order.paid_fen += payment.amount_fen
    order.version += 1
    await session.flush()
    await publish(
        session,
        order,
        "PAYMENT_CONFIRMED",
        {
            "payment_id": str(payment.id),
            "channel": payment.channel,
            "amount_fen": payment.amount_fen,
        },
        actor=actor,
    )
    if order.status not in PAYABLE or order.paid_fen > order.total_fen:
        order.overpaid = True
        await session.flush()
        await publish(
            session,
            order,
            "PAYMENT_ON_VOID_ORDER",
            {"payment_id": str(payment.id), "status": order.status, "paid_fen": order.paid_fen},
            actor=actor,
        )
        return
    if order.paid_fen >= order.total_fen:
        await _mark_paid(session, order, actor=actor)


def ensure_payable(order: SalesOrder) -> None:
    if order.status not in PAYABLE:
        raise Conflict("TXN_ORDER_NOT_PAYABLE", "订单不在待支付状态")
    if is_expired(order):
        raise Conflict("TXN_QUOTE_EXPIRED", "报价已过期，请店员重新报价")


async def record_offline_payment(
    session: AsyncSession, order_id: uuid.UUID, data: OfflinePaymentIn, *, actor: Principal
) -> OrderOut:
    """店员登记线下收款（TXN-06）。可以分几笔，金额不超过未付金额。"""
    order = await load_order(session, order_id, lock=True)
    ensure_payable(order)
    if await has_initiated_payment(session, order.id):
        raise Conflict("TXN_PAYMENT_IN_PROGRESS", "顾客正在手机上支付，请等支付结束后再登记")
    due = order.total_fen - order.paid_fen
    if data.amount_fen <= 0 or data.amount_fen > due:
        raise AppError("TXN_AMOUNT_INVALID", f"金额必须大于 0 且不超过未付金额 {due} 分")
    now = clock.now()
    payment = Payment(
        id=new_id(),
        store_id=order.store_id,
        order_id=order.id,
        channel=data.channel,
        amount_fen=data.amount_fen,
        status=CONFIRMED,
        recorded_by=actor.staff_id,
        created_at=now,
        confirmed_at=now,
    )
    session.add(payment)
    await session.flush()
    await apply_payment(session, order, payment, actor=actor)
    await audit.record(
        session,
        actor=actor,
        action="txn.payment.offline",
        target_type="sales_order",
        target_id=order.id,
        after={
            "payment_id": str(payment.id),
            "channel": data.channel,
            "amount_fen": data.amount_fen,
        },
    )
    return await order_out(session, order)


# ---------- 改价 ----------

ADJUST_PERMISSION = {"DISCOUNT": "txn.discount", "ROUND_OFF": "txn.discount", "WAIVE": "txn.waive"}


async def adjust(
    session: AsyncSession, order_id: uuid.UUID, data: AdjustIn, *, actor: Principal
) -> OrderOut:
    """打折、抹零、免单（billing-rules §7）：加一行负数 ADJUSTMENT，原行不变。"""
    perm = ADJUST_PERMISSION[data.kind]
    if not actor.has(perm):
        raise Forbidden("CORE_PERMISSION_DENIED", "没有改价权限", details={"permission": perm})
    order = await load_order(session, order_id, lock=True)
    ensure_payable(order)
    if await has_initiated_payment(session, order.id):
        raise Conflict("TXN_PAYMENT_IN_PROGRESS", "顾客正在手机上支付，请等支付结束后再改价")
    due = order.total_fen - order.paid_fen
    if data.kind == "DISCOUNT":
        if data.rate_pct is None:
            raise AppError("TXN_ADJUST_INVALID", "请填写折扣")
        cut = order.total_fen - round_half_up(order.total_fen * Fraction(data.rate_pct, 100))
        desc = f"打折（{data.rate_pct}%）"
    elif data.kind == "ROUND_OFF":
        if data.amount_fen is None or data.amount_fen <= 0:
            raise AppError("TXN_ADJUST_INVALID", "请填写抹零金额")
        cut = data.amount_fen
        desc = "抹零"
    else:
        cut = due
        desc = "免单"
    if cut > due:
        raise AppError("TXN_ADJUST_TOO_MUCH", "改价后应付金额不能小于已付金额")
    if cut <= 0:
        raise AppError("TXN_ADJUST_INVALID", "改价金额必须大于 0")
    now = clock.now()
    seq = await session.scalar(
        select(func.max(OrderLine.seq)).where(OrderLine.order_id == order.id)
    )
    session.add(
        OrderLine(
            id=new_id(),
            order_id=order.id,
            seq=(seq or 0) + 1,
            kind=LINE_ADJUSTMENT,
            description=desc,
            amount_fen=-cut,
            snapshot={"kind": data.kind, "rate_pct": data.rate_pct},
            reason=data.reason,
            created_at=now,
            created_by=actor.staff_id,
        )
    )
    before = {"total_fen": order.total_fen, "adjust_fen": order.adjust_fen}
    order.adjust_fen -= cut
    order.total_fen -= cut
    order.version += 1
    await session.flush()
    await publish(
        session,
        order,
        "ORDER_ADJUSTED",
        {"kind": data.kind, "amount_fen": -cut, "total_fen": order.total_fen},
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action=f"txn.order.{data.kind.lower()}",
        target_type="sales_order",
        target_id=order.id,
        before=before,
        after={"total_fen": order.total_fen, "adjust_fen": order.adjust_fen},
        reason=data.reason,
    )
    if order.paid_fen >= order.total_fen:
        await _mark_paid(session, order, actor=actor)
    return await order_out(session, order)
