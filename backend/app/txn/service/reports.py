"""收入日报（TXN-10，S5d spec §4.2；口径见 docs/data/metrics.md §3）。

不落表：每次按订单、支付、退款和储值流水实时计算。金额一律整数分。
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.store import current_store_id
from app.mbr import service as mbr
from app.str import service as store
from app.txn.models import (
    CONFIRMED,
    DEPOSIT_SOURCES,
    LINE_ADJUSTMENT,
    LINE_COUPON,
    LINE_MEMBER_DISCOUNT,
    LINE_PRODUCT,
    LINE_PROMOTION,
    LINE_REDEMPTION,
    LINE_RENTAL,
    LINE_SEAT_TIME,
    LINE_WALLET_DISCOUNT,
    OUTSTANDING,
    PAID,
    REFUND_SUCCEEDED,
    SRC_CHECKOUT,
    SRC_MEMBERSHIP,
    SRC_PRODUCT,
    SRC_RENTAL_FEE,
    SRC_SEAT_DEBT,
    VOIDED,
    VOUCHER,
    WALLET,
    OrderLine,
    Payment,
    Refund,
    SalesOrder,
    VoucherRedemption,
)
from app.txn.schemas import DailyReport, DailyReportOut, HourRevenue
from app.txn.service.settings import report_max_days

OPERATING = (SRC_CHECKOUT, SRC_PRODUCT, SRC_SEAT_DEBT, SRC_RENTAL_FEE)
_LINE_FIELD = {
    LINE_SEAT_TIME: "seat_time_fen",
    LINE_PRODUCT: "product_fen",
    LINE_REDEMPTION: "member_discount_fen",
    LINE_MEMBER_DISCOUNT: "member_discount_fen",
    LINE_PROMOTION: "promotion_discount_fen",
    LINE_COUPON: "promotion_discount_fen",
    LINE_WALLET_DISCOUNT: "wallet_discount_fen",
    LINE_ADJUSTMENT: "adjustment_fen",
    LINE_RENTAL: "rental_fen",
}
_REVENUE_FIELDS = (
    "seat_time_fen",
    "product_fen",
    "member_discount_fen",
    "promotion_discount_fen",
    "wallet_discount_fen",
    "adjustment_fen",
    "wallet_bonus_fen",
    "voucher_diff_fen",
    "membership_fen",
    "refund_fen",
    "deposit_forfeited_fen",
    "rental_fen",
)


def amortize(
    paid_fen: int, valid_from: date, valid_to: date, refunds: Iterable[tuple[date, int]]
) -> dict[date, int]:
    """会员卡摊销（spec §4.2）：已付按有效天数平分，余数分到前几天。

    第一笔退款当天确认"已付 − 当天及以前的退款 − 之前已确认的摊销"，此后不再摊销；
    之后的退款在退款当天减去退款金额。合计恒等于 已付 − 已退。
    """
    n = (valid_to - valid_from).days + 1
    q, r = divmod(paid_fen, n) if n > 0 else (0, 0)
    plan = {valid_from + timedelta(days=i): q + (1 if i < r else 0) for i in range(max(n, 0))}
    by_day: dict[date, int] = defaultdict(int)
    for d, amount in refunds:
        by_day[d] += amount
    if not by_day:
        return plan
    first = min(by_day)
    out = {d: v for d, v in plan.items() if d < first}
    out[first] = paid_fen - by_day[first] - sum(out.values())
    for d, amount in by_day.items():
        if d > first:
            out[d] = -amount
    return out


async def _check_range(session: AsyncSession, first: date, last: date) -> None:
    limit = await report_max_days(session)
    if last < first or (last - first).days + 1 > limit:
        raise AppError(
            "TXN_REPORT_RANGE",
            f"日期范围要从早到晚，最长 {limit} 天",
            details={"limit": limit},
        )


async def daily(session: AsyncSession, first: date, last: date) -> DailyReportOut:
    await _check_range(session, first, last)
    start, end = await store.day_bounds(session, first, last)
    day_of = await store.day_resolver(session)
    sid = current_store_id()
    days: dict[Any, DailyReport] = {
        first + timedelta(days=i): DailyReport(business_day=first + timedelta(days=i))
        for i in range((last - first).days + 1)
    }
    await _tally(
        session,
        days,
        start=start,
        end=end,
        first=first,
        last=last,
        slot=day_of,
        debt_slot=lambda bday, _created: bday,
        amortization=day_of,
    )

    # 7. 经营收入与合计
    total = DailyReport(business_day=None)
    for rep in days.values():
        rep.revenue_fen = sum(getattr(rep, f) for f in _REVENUE_FIELDS)
        for name in DailyReport.model_fields:
            if name in ("business_day", "collected"):
                continue
            setattr(total, name, getattr(total, name) + getattr(rep, name))
        for ch, v in rep.collected.items():
            total.collected[ch] = total.collected.get(ch, 0) + v
    principal, bonus = await mbr.wallet_totals(session)
    debt = await session.scalar(
        select(
            func.coalesce(func.sum(func.greatest(SalesOrder.total_fen - SalesOrder.paid_fen, 0)), 0)
        ).where(SalesOrder.store_id == sid, SalesOrder.status == OUTSTANDING)
    )
    return DailyReportOut(
        days=list(days.values()),
        total=total,
        wallet_principal_fen=principal,
        wallet_bonus_fen=bonus,
        debt_outstanding_fen=int(debt or 0),
    )


async def _tally(
    session: AsyncSession,
    slots: dict[Any, DailyReport],
    *,
    start: datetime,
    end: datetime,
    first: date,
    last: date,
    slot: Callable[[datetime], Any],
    debt_slot: Callable[[date, datetime], Any],
    amortization: Callable[[datetime], date] | None,
) -> None:
    """按口径把 [start, end) 内的订单、支付、退款、储值流水记到各个格子：日报按营业日分格，
    按小时统计按小时分格（slot 把时刻映射到格子；落在格子外的不计）。"""
    sid = current_store_id()

    def add(key: Any, field: str, amount: int) -> None:
        rep = slots.get(key)
        if rep is not None and amount:
            setattr(rep, field, getattr(rep, field) + amount)

    def collect(key: Any, channel: str, amount: int) -> None:
        rep = slots.get(key)
        if rep is not None and amount:
            rep.collected[channel] = rep.collected.get(channel, 0) + amount

    # 1. 经营订单：结账 / 商品订单按付清时刻；欠款订单按生成那天
    recognized: dict[uuid.UUID, Any] = {}
    rows = await session.execute(
        select(SalesOrder.id, SalesOrder.paid_at).where(
            SalesOrder.store_id == sid,
            SalesOrder.source_type.in_((SRC_CHECKOUT, SRC_PRODUCT, SRC_RENTAL_FEE)),
            SalesOrder.status == PAID,
            SalesOrder.paid_at >= start,
            SalesOrder.paid_at < end,
        )
    )
    for oid, paid_at in rows.all():
        recognized[oid] = slot(paid_at)
    rows = await session.execute(
        select(
            SalesOrder.id, SalesOrder.business_day, SalesOrder.created_at, SalesOrder.total_fen
        ).where(
            SalesOrder.store_id == sid,
            SalesOrder.source_type == SRC_SEAT_DEBT,
            SalesOrder.status != VOIDED,
            SalesOrder.business_day >= first,
            SalesOrder.business_day <= last,
        )
    )
    for oid, bday, created, total in rows.all():
        key = debt_slot(bday, created)
        recognized[oid] = key
        add(key, "debt_new_fen", total)
    if recognized:
        lines = await session.execute(
            select(OrderLine.order_id, OrderLine.kind, func.sum(OrderLine.amount_fen))
            .where(OrderLine.order_id.in_(recognized))
            .group_by(OrderLine.order_id, OrderLine.kind)
        )
        for oid, kind, amount in lines.all():
            field = _LINE_FIELD.get(kind)
            if field:
                add(recognized[oid], field, int(amount))

    # 2. 储值流水（赠送抵扣、退回本金、储值统计）
    ledger = await mbr.ledger_entries(session, start, end)
    bonus_spent: dict[uuid.UUID, int] = defaultdict(int)
    for e in ledger:
        d = slot(e.created_at)
        if e.type == "TOPUP":
            add(d, "topup_principal_fen", e.amount_fen)
        elif e.type == "BONUS":
            add(d, "topup_bonus_fen", e.amount_fen)
        elif e.type == "SPEND":
            field = (
                "wallet_spend_principal_fen"
                if e.bucket == "PRINCIPAL"
                else "wallet_spend_bonus_fen"
            )
            add(d, field, -e.amount_fen)
            if e.bucket == "BONUS" and e.ref_id is not None:
                bonus_spent[e.ref_id] += -e.amount_fen
        elif e.amount_fen > 0:  # REFUND / REVERSAL 入账
            add(d, "wallet_refund_fen", e.amount_fen)
        else:  # 充值退款扣本金、赠送作废、调减
            add(d, "wallet_void_fen", -e.amount_fen)

    # 3. 支付：收款、售卡、补缴欠款、团购券差价、赠送抵扣
    pays = (
        await session.execute(
            select(Payment, SalesOrder.source_type)
            .join(SalesOrder, SalesOrder.id == Payment.order_id)
            .where(
                Payment.store_id == sid,
                Payment.status == CONFIRMED,
                Payment.confirmed_at >= start,
                Payment.confirmed_at < end,
            )
        )
    ).all()
    settle = await _settle_prices(session, [p.id for p, src in pays if p.channel == VOUCHER])
    for p, src in pays:
        d = slot(p.confirmed_at)
        collect(d, p.channel, p.amount_fen)
        if src == SRC_MEMBERSHIP:
            add(d, "membership_sales_fen", p.amount_fen)
        if src == SRC_SEAT_DEBT:
            add(d, "debt_repaid_fen", p.amount_fen)
        if src in OPERATING:
            if p.channel == VOUCHER:
                add(d, "voucher_diff_fen", settle.get(p.id, 0) - p.amount_fen)
            elif p.channel == WALLET:
                add(d, "wallet_bonus_fen", -bonus_spent.get(p.id, 0))

    # 4. 退款：收款扣减、经营订单退款
    refs = (
        await session.execute(
            select(Refund, SalesOrder.source_type)
            .join(SalesOrder, SalesOrder.id == Refund.order_id)
            .where(
                Refund.store_id == sid,
                Refund.status == REFUND_SUCCEEDED,
                Refund.completed_at >= start,
                Refund.completed_at < end,
            )
        )
    ).all()
    refund_settle = await _settle_prices(
        session, [r.payment_id for r, src in refs if r.channel == VOUCHER]
    )
    wallet_refund_payments = {
        r.payment_id for r, src in refs if r.channel == WALLET and src in OPERATING
    }
    for r, src in refs:
        assert r.completed_at is not None
        d = slot(r.completed_at)
        collect(d, r.channel, -r.amount_fen)
        if src == SRC_MEMBERSHIP:
            add(d, "membership_sales_fen", -r.amount_fen)
        if src == SRC_SEAT_DEBT:
            add(d, "debt_repaid_fen", -r.overpaid_fen)
        if src in OPERATING:
            # 多收的钱没有计入收入，退回时也不减（S51）
            add(d, "refund_fen", r.overpaid_fen)
            if r.channel == VOUCHER:
                add(d, "refund_fen", -refund_settle.get(r.payment_id, 0))
            elif r.channel != WALLET:
                add(d, "refund_fen", -r.amount_fen)
    for e in ledger:  # 储值退款只算退回的本金
        if e.type == "REFUND" and e.bucket == "PRINCIPAL" and e.ref_type == "PAYMENT":
            if e.ref_id in wallet_refund_payments and e.amount_fen > 0:
                add(slot(e.created_at), "refund_fen", -e.amount_fen)

    # 5. 没收的押金：没收当天按"已付 − 已退"计入收入（S7a spec §4.7）
    rows = await session.execute(
        select(SalesOrder.forfeited_at, SalesOrder.paid_fen - SalesOrder.refunded_fen).where(
            SalesOrder.store_id == sid,
            SalesOrder.source_type.in_(DEPOSIT_SOURCES),
            SalesOrder.forfeited_at >= start,
            SalesOrder.forfeited_at < end,
        )
    )
    for at, amount in rows.all():
        add(slot(at), "deposit_forfeited_fen", int(amount))

    # 6. 会员卡摊销（按天摊，没有时刻：按小时统计时不计）
    if amortization is not None:
        for d, amount in (await _membership_amortization(session, amortization)).items():
            add(d, "membership_fen", amount)


async def hourly(session: AsyncSession, day: date) -> list[HourRevenue]:
    """营业日内每小时的经营收入（M-01「今日营收 · 按小时」）：口径同日报，
    按付清 / 收款 / 退款时刻落到小时；
    会员卡摊销按天计、没有时刻，不计入（所以各小时加起来 = 当天经营收入 − 会员卡摊销）。"""
    start, end = await store.day_bounds(session, day, day)
    zone = ZoneInfo((await store.get_store(session)).timezone)
    count = int((end - start).total_seconds() // 3600)
    slots: dict[Any, DailyReport] = {i: DailyReport(business_day=day) for i in range(count)}

    def slot(at: datetime) -> int:
        return int((at - start).total_seconds() // 3600)

    await _tally(
        session,
        slots,
        start=start,
        end=end,
        first=day,
        last=day,
        slot=slot,
        debt_slot=lambda _bday, created: slot(created),
        amortization=None,
    )
    return [
        HourRevenue(
            hour=(start + timedelta(hours=i)).astimezone(zone).hour,
            start_at=start + timedelta(hours=i),
            revenue_fen=sum(getattr(rep, f) for f in _REVENUE_FIELDS),
        )
        for i, rep in slots.items()
    ]


async def _settle_prices(
    session: AsyncSession, payment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not payment_ids:
        return {}
    rows = await session.execute(
        select(VoucherRedemption.payment_id, VoucherRedemption.settle_price_fen).where(
            VoucherRedemption.payment_id.in_(payment_ids)
        )
    )
    return dict(rows.all())


async def _membership_amortization(session: AsyncSession, day_of) -> dict[date, int]:  # type: ignore[no-untyped-def]
    """全部已付的会员卡订单的摊销，按营业日汇总（MVP 数据量小，不按窗口裁剪）。"""
    orders = dict(
        (
            await session.execute(
                select(SalesOrder.id, func.least(SalesOrder.paid_fen, SalesOrder.total_fen)).where(
                    SalesOrder.store_id == current_store_id(),
                    SalesOrder.source_type == SRC_MEMBERSHIP,
                    SalesOrder.paid_fen > 0,
                )
            )
        ).all()
    )
    validity = await mbr.memberships_by_orders(session, list(orders))
    refunds: dict[uuid.UUID, list[tuple[date, int]]] = defaultdict(list)
    if orders:
        rows = await session.execute(
            select(
                Refund.order_id, Refund.completed_at, Refund.amount_fen - Refund.overpaid_fen
            ).where(
                Refund.order_id.in_(orders),
                Refund.status == REFUND_SUCCEEDED,
                Refund.amount_fen > Refund.overpaid_fen,
            )
        )
        for oid, at, amount in rows.all():
            refunds[oid].append((day_of(at), amount))
    out: dict[date, int] = defaultdict(int)
    for oid, (a, b) in validity.items():
        for d, v in amortize(orders[oid], a, b, refunds.get(oid, [])).items():
            out[d] += v
    return out
