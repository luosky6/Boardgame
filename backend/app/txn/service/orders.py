"""订单：报价、作废、欠款、坏账、改价、线下收款、付清（S5a spec §4.3~§4.6）。

并发：对订单的写操作都先锁住订单行（FOR UPDATE），已付金额只在锁内累加。
订单行只追加；改价是单独的 ADJUSTMENT 行，不改原来的行（billing-rules §7）。
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from fractions import Fraction

from sqlalchemy import exists, func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.money import round_half_up
from app.core.store import current_store_id
from app.core.tokens import new_token
from app.iam import service as iam
from app.mbr import service as mbr
from app.plt.service import audit, events
from app.str import service as str_service
from app.txn.models import (
    CHARGE_BILLED,
    CHARGE_PENDING,
    CONFIRMED,
    DEPOSIT_SOURCES,
    INITIATED,
    LINE_ADJUSTMENT,
    LINE_MEMBER_DISCOUNT,
    LINE_PRODUCT,
    LINE_PROMOTION,
    LINE_REDEMPTION,
    LINE_SEAT_TIME,
    LINE_WALLET_DISCOUNT,
    OUTSTANDING,
    PAID,
    PAYABLE,
    QUOTED,
    SRC_CHECKOUT,
    SRC_PRODUCT,
    SRC_SEAT_DEBT,
    SRC_TOPUP,
    SRC_WRITE_OFF,
    TIME_SOURCES,
    VOIDED,
    WRITTEN_OFF,
    FirstTimeOrder,
    OrderLine,
    Payment,
    PaymentAllocation,
    PendingCharge,
    Refund,
    SalesOrder,
    VoucherRedemption,
)
from app.txn.pricing import PricingError, Segment, day_type_of, seat_fee
from app.txn.promotions import (
    BENEFIT,
    Candidate,
    Choice,
    NewCustomerConfig,
    Promo,
    SeatInput,
    choose,
    raw_discount,
)
from app.txn.schemas import (
    AdjustIn,
    OfflinePaymentIn,
    OrderBrief,
    OrderLineOut,
    OrderOut,
    PaymentOut,
    RefundOut,
    SeatQuoteItem,
    VoucherRedemptionOut,
)
from app.txn.service import benefits, coupons
from app.txn.service import pricing as pricing_service
from app.txn.service import promotions as promotion_service
from app.txn.service.benefits import PricedSeat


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


WALLET_DISCOUNT_SOURCES = (*TIME_SOURCES, SRC_PRODUCT)


async def _lines(session: AsyncSession, order_id: uuid.UUID) -> list[OrderLine]:
    return list(
        (await session.execute(select(OrderLine).where(OrderLine.order_id == order_id))).scalars()
    )


def _product_net(lines: list[OrderLine], flag: str, want: bool) -> int:
    """商品行里分类规则 flag == want 的净额（扣掉会员商品折扣分到这部分的金额）。"""
    gross = sum(
        x.amount_fen
        for x in lines
        if x.kind == LINE_PRODUCT and bool(x.snapshot.get(flag, True)) == want
    )
    key = {"wallet_discount_allowed": "wd_cut", "wallet_allowed": "blocked_cut"}[flag]
    cut = sum(int(x.snapshot.get(key, 0)) for x in lines if x.kind == LINE_MEMBER_DISCOUNT)
    return max(gross - cut, 0)


def _wallet_discount_ok(snapshot: dict[str, object]) -> bool:
    return bool(snapshot.get("wallet_allowed", True)) and bool(
        snapshot.get("wallet_discount_allowed", True)
    )


async def wallet_cap(
    session: AsyncSession, order: SalesOrder, lines: list[OrderLine] | None = None
) -> int:
    """储值最多能付多少（S5c spec §4.4）：未付金额 − 不允许储值的商品净额。"""
    due = max(order.total_fen - order.paid_fen, 0) if order.status in PAYABLE else 0
    # 充值、押金不能用储值付（押金没收要计入收入，不能混入赠送金额）
    if order.source_type in (SRC_TOPUP, *DEPOSIT_SOURCES) or due == 0:
        return 0
    lines = lines if lines is not None else await _lines(session, order.id)
    return max(due - _product_net(lines, "wallet_allowed", False), 0)


async def discountable_fen(
    session: AsyncSession, order: SalesOrder, lines: list[OrderLine] | None = None
) -> int:
    """可享受储值支付折扣的金额（S5b spec §4.6、S5c spec §4.4）：

    - 时长费：没用优惠或所用优惠都可叠加的玩家的（时长费 − 会员优惠 − 自动优惠 − 券）；
    - 商品：分类允许储值支付且允许储值折扣的商品净额；
    扣掉已有的储值折扣覆盖的部分，不超过储值能付的上限。
    """
    if order.source_type not in WALLET_DISCOUNT_SOURCES:
        return 0
    lines = lines if lines is not None else await _lines(session, order.id)
    # 用了不可叠加的优惠（会员权益、自动优惠、券）的玩家不享受储值折扣
    base = sum(max(x.net_fen, 0) for x in coupons.seat_nets(lines).values() if x.all_stackable)
    gross = sum(
        x.amount_fen for x in lines if x.kind == LINE_PRODUCT and _wallet_discount_ok(x.snapshot)
    )
    cut = sum(int(x.snapshot.get("wd_cut", 0)) for x in lines if x.kind == LINE_MEMBER_DISCOUNT)
    base += max(gross - cut, 0)
    # 已经享受过储值折扣的原价部分（折扣行快照里记了覆盖的原价）
    base -= sum(
        int(x.snapshot.get("covered_fen", 0)) for x in lines if x.kind == LINE_WALLET_DISCOUNT
    )
    return max(0, min(base, await wallet_cap(session, order, lines)))


async def wallet_price(session: AsyncSession, order: SalesOrder) -> tuple[int, int]:
    """（可打折金额, 用储值付清时的应付）。"""
    due = max(order.total_fen - order.paid_fen, 0) if order.status in PAYABLE else 0
    if order.source_type == SRC_TOPUP or due == 0:
        return 0, due
    pct = (await mbr.get_settings(session)).pay_discount_pct
    e = await discountable_fen(session, order)
    return e, due - e + round_half_up(Fraction(e * pct, 100))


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
    refunds = (
        await session.execute(
            select(Refund).where(Refund.order_id == order.id).order_by(Refund.created_at)
        )
    ).scalars()
    vouchers = (
        await session.execute(
            select(VoucherRedemption)
            .where(VoucherRedemption.order_id == order.id)
            .order_by(VoucherRedemption.created_at)
        )
    ).scalars()
    now = clock.now()
    wallet = await wallet_price(session, order)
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
        # 与 leaving.has_unfinished_refund 使用同一口径，未入账的多收单整笔退清。
        overpayment_pending_fen=(
            max(
                order.paid_fen
                - order.refunded_fen
                - (order.total_fen if order.status == PAID else 0),
                0,
            )
            if order.overpaid
            else 0
        ),
        payment_in_progress=await has_initiated_payment(session, order.id),
        wallet_discountable_fen=wallet[0],
        wallet_price_fen=wallet[1],
        wallet_cap_fen=await wallet_cap(session, order),
        refunded_fen=order.refunded_fen,
        created_at=order.created_at,
        paid_at=order.paid_at,
        lines=[OrderLineOut.model_validate(x) for x in lines],
        payments=[PaymentOut.model_validate(p) for p in payments],
        refunds=[RefundOut.model_validate(r) for r in refunds],
        vouchers=[VoucherRedemptionOut.model_validate(v) for v in vouchers],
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
    before_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[OrderBrief]:
    """新的在前。翻页用 before_id（上一页最后一张的 id）：同一时刻的订单不漏、不重复（S47）。"""
    stmt = select(SalesOrder).where(SalesOrder.store_id == current_store_id())
    if business_day is not None:
        stmt = stmt.where(SalesOrder.business_day == business_day)
    if status is not None:
        stmt = stmt.where(SalesOrder.status == status)
    if before is not None:
        stmt = stmt.where(SalesOrder.created_at < before)
    if before_id is not None:
        last = await session.scalar(
            select(SalesOrder.created_at).where(
                SalesOrder.id == before_id, SalesOrder.store_id == current_store_id()
            )
        )
        if last is None:
            raise NotFound("TXN_ORDER_NOT_FOUND", "订单不存在")
        stmt = stmt.where(tuple_(SalesOrder.created_at, SalesOrder.id) < tuple_(last, before_id))
    rows = await session.execute(
        stmt.order_by(SalesOrder.created_at.desc(), SalesOrder.id.desc()).limit(limit)
    )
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


@dataclass
class _Priced:
    version_id: uuid.UUID
    snapshot: dict[str, object]
    minutes: int
    amount_fen: int
    description: str
    desc_params: dict[str, object]
    seat: PricedSeat


async def _price_item(
    session: AsyncSession, item: SeatQuoteItem, type_cache: dict[uuid.UUID, str]
) -> _Priced:
    """一个玩家的时长费原价。"""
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
    day_type = day_type_of(day, holidays)
    try:
        fee = seat_fee(
            segs,
            config=config,
            day_type=day_type,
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
    return _Priced(
        version_id=version_id,
        snapshot=snapshot,
        minutes=minutes,
        amount_fen=fee.amount_fen,
        description=f"{item.label} 时长费 {minutes} 分钟",
        desc_params={"label": item.label, "minutes": minutes},
        seat=PricedSeat(
            seat_id=item.seat_id,
            label=item.label,
            user_id=item.user_id,
            fee=fee,
            day_type=day_type,
            business_day=day,
            type_ids=[f.table_type_id for f in fee.segments],
        ),
    )


@dataclass
class _Line:
    kind: str
    amount_fen: int
    description: str
    ref_type: str | None = None
    ref_id: uuid.UUID | None = None
    minutes: int | None = None
    snapshot: dict[str, object] = field(default_factory=dict)
    desc_code: str | None = None  # 说明模板码 + 参数，前端按码翻译（S22）；旧行没有
    desc_params: dict[str, object] = field(default_factory=dict)


async def _returning_users(session: AsyncSession, user_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """付清过时长费订单的用户（不是新客，S10a spec §3.1）。"""
    rows = await session.scalars(
        select(FirstTimeOrder.user_id).where(
            FirstTimeOrder.store_id == current_store_id(), FirstTimeOrder.user_id.in_(user_ids)
        )
    )
    return set(rows)


def _choose_discounts(
    seat: benefits.PricedSeat,
    red: benefits.Redemption | None,
    promos: list[Promo],
    returning: set[uuid.UUID],
) -> Choice:
    """一个玩家的优惠：会员权益 + 自动优惠，互斥或叠加取更便宜的（S10a spec §3.2）。"""
    cands: list[Candidate] = []
    if red is not None:
        cands.append(Candidate(BENEFIT, red.amount_fen, bool(red.snapshot.get("stackable")), red))
    si = SeatInput(
        fee=seat.fee,
        day_type=seat.day_type,
        business_day=seat.business_day,
        type_ids=seat.type_ids,
        new_customer=seat.user_id is not None and seat.user_id not in returning,
    )
    for promo in promos:
        amount = raw_discount(promo, si)
        if amount > 0:
            fixed = isinstance(promo.config, NewCustomerConfig) and promo.config.mode == "AMOUNT"
            cands.append(Candidate(promo.kind, amount, promo.stackable, promo, fixed))
    return choose(seat.fee.amount_fen, cands)


async def _seat_lines(
    session: AsyncSession,
    items: list[SeatQuoteItem],
    *,
    with_benefits: bool,
    payer_user_id: uuid.UUID | None,
) -> tuple[list[_Line], list[str]]:
    """时长费行；每个玩家后面跟用上的优惠：会员权益 REDEMPTION、自动优惠 PROMOTION（S10a）。"""
    type_cache: dict[uuid.UUID, str] = {}
    priced = [await _price_item(session, it, type_cache) for it in items]
    reds = (
        await benefits.apply_benefits(
            session, [p.seat for p in priced], payer_user_id=payer_user_id
        )
        if with_benefits
        else [None] * len(priced)
    )
    promos = (
        await promotion_service.active_promotions(
            session,
            min(p.seat.business_day for p in priced),
            max(p.seat.business_day for p in priced),
        )
        if with_benefits and priced
        else []
    )
    users = [p.seat.user_id for p in priced if p.seat.user_id is not None]
    returning = await _returning_users(session, users) if promos and users else set()
    lines: list[_Line] = []
    for it, p, red in zip(items, priced, reds, strict=True):
        p.snapshot["user_id"] = str(it.user_id) if it.user_id else None
        lines.append(
            _Line(
                LINE_SEAT_TIME,
                p.amount_fen,
                p.description,
                "SEAT",
                it.seat_id,
                p.minutes,
                p.snapshot,
                "SEAT_TIME_FEE",
                p.desc_params,
            )
        )
        choice = _choose_discounts(p.seat, red, promos, returning)
        for cand, amount in zip(choice.items, choice.amounts, strict=True):
            if isinstance(cand.ref, benefits.Redemption):
                r = cand.ref
                lines.append(
                    _Line(
                        LINE_REDEMPTION,
                        -amount,
                        r.description,
                        "MEMBERSHIP",
                        uuid.UUID(str(r.snapshot["membership_id"])),
                        None,
                        r.snapshot,
                        r.desc_code,
                        r.desc_params,
                    )
                )
                continue
            promo = cand.ref
            assert isinstance(promo, Promo)
            lines.append(
                _Line(
                    LINE_PROMOTION,
                    -amount,
                    f"{it.label} {promo.name}",
                    "PROMOTION",
                    uuid.UUID(promo.id),
                    None,
                    {
                        "promotion_id": promo.id,
                        "version": promo.version,
                        "kind": promo.kind,
                        "name": promo.name,
                        "stackable": promo.stackable,
                        "seat_id": str(it.seat_id),
                        "business_day": p.seat.business_day.isoformat(),
                        "raw_fen": cand.amount_fen,
                    },
                    "PROMOTION",
                    {"label": it.label, "name": promo.name},
                )
            )
    return lines, sorted({str(p.version_id) for p in priced})


@dataclass
class ProductItem:
    """一行商品的输入：来自待结账点单（charge_id）或下单即付的购物车。"""

    product_id: uuid.UUID
    name: str
    unit_price_fen: int
    qty: int
    rules: dict[str, object]
    charge_id: uuid.UUID | None = None
    seat_id: uuid.UUID | None = None


def _share(cut: int, part: int, base: int) -> int:
    return round_half_up(Fraction(cut * part, base)) if base else 0


async def product_lines(
    session: AsyncSession,
    items: list[ProductItem],
    *,
    label: str,
    owner: uuid.UUID | None,
    others: bool,
    day: date,
    with_discount: bool,
) -> list[_Line]:
    """商品行 + 一行会员商品折扣（S5c spec §4.3：按玩家合计、四舍五入一次）。"""
    lines = [
        _Line(
            LINE_PRODUCT,
            it.unit_price_fen * it.qty,
            f"{label}{it.name} ×{it.qty}",
            "CHARGE" if it.charge_id else "PRODUCT",
            it.charge_id or it.product_id,
            None,
            {
                "product_id": str(it.product_id),
                "seat_id": str(it.seat_id) if it.seat_id else None,
                "unit_price_fen": it.unit_price_fen,
                "qty": it.qty,
                **it.rules,
            },
        )
        for it in items
    ]
    if not (with_discount and owner and items):
        return lines
    found = await benefits.product_discount(session, owner, day, others=others)
    if found is None:
        return lines
    pct, card = found

    def amount(pred: object) -> int:
        return sum(
            it.unit_price_fen * it.qty
            for it in items
            if it.rules.get("member_discount_allowed", True) and pred(it)  # type: ignore[operator]
        )

    base = amount(lambda it: True)
    cut = base - round_half_up(Fraction(base * pct, 100))
    if cut <= 0:
        return lines
    wd = amount(lambda it: _wallet_discount_ok(it.rules))
    blocked = amount(lambda it: not it.rules.get("wallet_allowed", True))
    lines.append(
        _Line(
            LINE_MEMBER_DISCOUNT,
            -cut,
            f"{label}会员商品折扣（{card.product_name} {pct}%）",
            "MEMBERSHIP",
            card.membership_id,
            None,
            {
                "membership_id": str(card.membership_id),
                "benefit_version_id": str(card.benefit_version_id),
                "pct": pct,
                "base_fen": base,
                "wd_cut": _share(cut, wd, base),
                "blocked_cut": _share(cut, blocked, base),
                "for_others": others,
            },
            "MEMBER_PRODUCT_DISCOUNT",
            {"label": label, "plan": card.product_name, "pct": pct},
        )
    )
    return lines


def charge_item(c: PendingCharge) -> ProductItem:
    return ProductItem(
        product_id=c.product_id,
        name=c.name,
        unit_price_fen=c.unit_price_fen,
        qty=c.qty,
        rules=dict(c.rules),
        charge_id=c.id,
        seat_id=c.seat_id,
    )


async def _lock_pending(session: AsyncSession, seat_ids: list[uuid.UUID]) -> list[PendingCharge]:
    if not seat_ids:
        return []
    rows = await session.execute(
        select(PendingCharge)
        .where(PendingCharge.seat_id.in_(seat_ids), PendingCharge.status == CHARGE_PENDING)
        .order_by(PendingCharge.created_at, PendingCharge.id)
        .with_for_update()
    )
    return list(rows.scalars())


async def _create_order(
    session: AsyncSession,
    *,
    lines: list[_Line],
    source_type: str,
    source_id: uuid.UUID,
    status: str,
    bill_to_user_id: uuid.UUID | None,
    actor: Principal,
    expires_at: datetime | None = None,
    pricing_version_ids: list[str] | None = None,
    seat_ids: list[uuid.UUID] | None = None,
) -> SalesOrder:
    if bill_to_user_id is not None:
        # 只拦住同时进行的注销；以前注销的人仍要能结账、归还租借（S39 spec §3）
        await iam.hold_user(session, bill_to_user_id)
    now = clock.now()
    day = await str_service.business_day(session, now)
    subtotal = sum(x.amount_fen for x in lines if x.amount_fen > 0)
    adjust = sum(x.amount_fen for x in lines if x.amount_fen < 0)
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
        adjust_fen=adjust,
        total_fen=subtotal + adjust,
        paid_fen=0,
        pricing_version_ids=pricing_version_ids or [],
        quote_expires_at=expires_at,
        created_at=now,
        created_by=actor.staff_id,
    )
    session.add(order)
    await session.flush()
    for i, x in enumerate(lines):
        session.add(
            OrderLine(
                id=new_id(),
                order_id=order.id,
                seq=i + 1,
                kind=x.kind,
                ref_type=x.ref_type,
                ref_id=x.ref_id,
                description=x.description,
                desc_code=x.desc_code,
                desc_params=x.desc_params,
                minutes=x.minutes,
                amount_fen=x.amount_fen,
                snapshot=x.snapshot,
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
            "seat_ids": [str(x) for x in seat_ids or []],
        },
        actor=actor,
    )
    return order


async def _time_order(
    session: AsyncSession,
    *,
    items: list[SeatQuoteItem],
    source_type: str,
    source_id: uuid.UUID,
    status: str,
    bill_to_user_id: uuid.UUID | None,
    actor: Principal,
    expires_at: datetime | None = None,
    payer_user_id: uuid.UUID | None = None,
) -> SalesOrder:
    """时长费订单，带上这些玩家的待结账点单（S5c spec §4.3）。

    坏账订单不享受会员权益和会员商品折扣（open-questions #12）。
    """
    with_benefits = source_type in TIME_SOURCES
    seat_lines, versions = await _seat_lines(
        session, items, with_benefits=with_benefits, payer_user_id=payer_user_id
    )
    charges = await _lock_pending(session, [it.seat_id for it in items])
    mode = (await benefits.get_member_pricing(session)).identity if with_benefits else "SEAT_USER"
    groups: list[list[_Line]] = []
    for x in seat_lines:
        if x.kind == LINE_SEAT_TIME:
            groups.append([])
        groups[-1].append(x)
    lines: list[_Line] = []
    for it, group in zip(items, groups, strict=True):
        lines.extend(group)
        mine = [charge_item(c) for c in charges if c.seat_id == it.seat_id]
        if not mine:
            continue
        owner, others = benefits.owner_of(mode, it.user_id, payer_user_id)
        lines.extend(
            await product_lines(
                session,
                mine,
                label=f"{it.label} ",
                owner=owner,
                others=others,
                day=date.fromisoformat(str(group[0].snapshot["business_day"])),
                with_discount=with_benefits,
            )
        )
    order = await _create_order(
        session,
        lines=lines,
        source_type=source_type,
        source_id=source_id,
        status=status,
        bill_to_user_id=bill_to_user_id,
        actor=actor,
        expires_at=expires_at,
        pricing_version_ids=versions,
        seat_ids=[it.seat_id for it in items],
    )
    for c in charges:
        c.status, c.order_id = CHARGE_BILLED, order.id
        c.version += 1
    await session.flush()
    return order


async def quote(
    session: AsyncSession,
    *,
    checkout_id: uuid.UUID,
    items: list[SeatQuoteItem],
    actor: Principal,
    payer_user_id: uuid.UUID | None = None,
) -> OrderOut:
    """结账报价：一张结账单一张订单，每个玩家一行（R33）。保留时间取门店设置（R12）。

    会员权益自动应用（S5b spec §4.5）；payer_user_id 只在"会员价按付款人算"时使用。
    """
    store = await str_service.get_store(session)
    order = await _time_order(
        session,
        items=items,
        source_type=SRC_CHECKOUT,
        source_id=checkout_id,
        status=QUOTED,
        bill_to_user_id=None,
        actor=actor,
        expires_at=clock.now() + timedelta(minutes=store.quote_hold_minutes),
        payer_user_id=payer_user_id,
    )
    if payer_user_id is not None:
        await coupons.lock_best(session, order, payer_user_id, actor=actor)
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
    await coupons.release(session, order.id)
    # 取消结账时点单保留（billing-rules §5）：回到待结账
    await session.execute(
        update(PendingCharge)
        .where(PendingCharge.order_id == order.id, PendingCharge.status == CHARGE_BILLED)
        .values(status=CHARGE_PENDING, order_id=None, version=PendingCharge.version + 1)
    )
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
        order = await _time_order(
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
        order = await _time_order(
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
    await benefits.on_paid(session, order, actor=actor)


mark_paid = _mark_paid  # 换券后合计为 0 时直接付清（pay.apply_coupon）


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
        desc, code, params = f"打折（{data.rate_pct}%）", "DISCOUNT_RATE", {"rate": data.rate_pct}
    elif data.kind == "ROUND_OFF":
        if data.amount_fen is None or data.amount_fen <= 0:
            raise AppError("TXN_ADJUST_INVALID", "请填写抹零金额")
        cut = data.amount_fen
        desc, code, params = "抹零", "ROUND_OFF", {}
    else:
        cut = due
        desc, code, params = "免单", "FREE_ORDER", {}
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
            desc_code=code,
            desc_params=params,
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
