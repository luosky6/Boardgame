"""桌游回本与采购建议（S17，DAT-12）。数字都来自其他模块的只读统计接口，DAT 不读别人的表。

分摊口径（spec §3.1）：每个玩家已付清的标价桌费平均到其计时区间的每一分钟，
某一时刻桌位会话上有 k 盒（修正类在桌记录不计），每盒分得 1/k；没有桌游的时段不分摊。
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.money import round_half_up
from app.core.store import current_store_id
from app.dat.schemas import (
    BuyAdvice,
    IdleAdvice,
    PaybackCopy,
    PaybackReport,
    PaybackTitle,
    PurchaseAdvice,
    PurchaseAdviceSettings,
    RestockAdvice,
)
from app.gam import service as gam
from app.ops import service as ops
from app.plt.service import audit, config
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn

SETTINGS_KEY = "dat.purchase_advice"
ADVICE_MAX = 50
SHANGHAI = ZoneInfo("Asia/Shanghai")
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
UNMET_WEIGHT = 2  # 热门补货排序：每盒游玩次数 + 未满足次数 × 2（open-questions）

Span = tuple[datetime, datetime]


def allocate(
    fee_fen: int, span: Span, placements: list[tuple[uuid.UUID, datetime, datetime]]
) -> tuple[dict[uuid.UUID, Fraction], Fraction]:
    """把一个玩家的桌费按时间切片分给当时在桌的库存。返回（每盒分得，未归属）。"""
    s, e = span
    us = timedelta(microseconds=1)
    total = (e - s) // us
    if fee_fen <= 0 or total <= 0:
        return {}, Fraction(max(fee_fen, 0))
    clipped = [(c, max(a, s), min(b, e)) for c, a, b in placements if a < e and b > s]
    cuts = sorted({s, e, *(a for _, a, _ in clipped), *(b for _, _, b in clipped)})
    share: dict[uuid.UUID, Fraction] = defaultdict(Fraction)
    rest = Fraction(0)
    for lo, hi in zip(cuts, cuts[1:], strict=False):
        part = Fraction(fee_fen * ((hi - lo) // us), total)
        on = {c for c, a, b in clipped if a <= lo and b >= hi}
        if not on:
            rest += part
            continue
        for c in on:
            share[c] += part / len(on)
    return dict(share), rest


async def payback(session: AsyncSession) -> PaybackReport:
    now = clock.now()
    copies = await gam.purchase_copies(session)
    placements = await gam.stat_placements(session, EPOCH, now + timedelta(days=1))
    fees = await txn.seat_time_fees(session)
    spans = await ses.seat_spans(session, list(fees))

    by_session: dict[uuid.UUID, list[tuple[uuid.UUID, datetime, datetime]]] = defaultdict(list)
    plays: dict[uuid.UUID, int] = defaultdict(int)
    last: dict[uuid.UUID, datetime] = {}
    for p in placements:
        by_session[p.table_session_id].append((p.copy_id, p.placed_at, p.ended_at or now))
        plays[p.copy_id] += 1
        last[p.copy_id] = max(last.get(p.copy_id, p.placed_at), p.placed_at)

    fee_share: dict[uuid.UUID, Fraction] = defaultdict(Fraction)
    unattributed = Fraction(0)
    for sp in spans:
        got, rest = allocate(
            fees[sp.seat_id], (sp.started_at, sp.end_at or now), by_session[sp.table_session_id]
        )
        for c, v in got.items():
            fee_share[c] += v
        unattributed += rest

    rentals = await gam.rental_copies(session)
    rental_income: dict[uuid.UUID, int] = defaultdict(int)
    for rid, fen in (await txn.rental_fee_income(session)).items():
        if rid in rentals:
            rental_income[rentals[rid]] += fen

    groups: dict[uuid.UUID, list[PaybackCopy]] = defaultdict(list)
    names: dict[uuid.UUID, str] = {}
    for c in copies:
        fee = round_half_up(fee_share.get(c.copy_id, Fraction(0)))
        rent = rental_income.get(c.copy_id, 0)
        income = fee + rent
        price = c.purchase_price_fen
        n = plays.get(c.copy_id, 0)
        groups[c.title_id].append(
            PaybackCopy(
                copy_id=c.copy_id,
                code=c.code,
                status=c.status,
                purchase_price_fen=price,
                purchased_on=c.purchased_on,
                purchase_channel=c.purchase_channel,
                plays=n,
                table_fee_fen=fee,
                rental_fen=rent,
                income_fen=income,
                payback=round(income / price, 4) if price else None,
                cost_per_play_fen=round_half_up(Fraction(price, n))
                if price is not None and n
                else None,
                last_played_at=last.get(c.copy_id),
            )
        )
        names[c.title_id] = c.title_name

    titles = []
    for tid, items in groups.items():
        priced = [i for i in items if i.purchase_price_fen is not None]
        cost = sum(i.purchase_price_fen or 0 for i in priced)
        priced_income = sum(i.income_fen for i in priced)
        priced_plays = sum(i.plays for i in priced)
        lasts = [i.last_played_at for i in items if i.last_played_at]
        titles.append(
            PaybackTitle(
                title_id=tid,
                name=names[tid],
                copies=len(items),
                priced_copies=len(priced),
                cost_fen=cost,
                plays=sum(i.plays for i in items),
                income_fen=sum(i.income_fen for i in items),
                priced_income_fen=priced_income,
                payback=round(priced_income / cost, 4) if cost else None,
                cost_per_play_fen=round_half_up(Fraction(cost, priced_plays))
                if priced and priced_plays
                else None,
                last_played_at=max(lasts) if lasts else None,
                items=items,
            )
        )
    titles.sort(key=lambda t: (-t.income_fen, t.name))
    return PaybackReport(
        titles=titles,
        total_cost_fen=sum(t.cost_fen for t in titles),
        total_income_fen=sum(t.income_fen for t in titles),
        unattributed_fee_fen=round_half_up(unattributed),
        unpriced_copies=sum(t.copies - t.priced_copies for t in titles),
    )


# ---------- 采购建议（spec §4） ----------


async def get_settings(session: AsyncSession) -> PurchaseAdviceSettings:
    value = await config.get(session, SETTINGS_KEY)
    return PurchaseAdviceSettings.model_validate(value) if value else PurchaseAdviceSettings()


async def put_settings(
    session: AsyncSession, data: PurchaseAdviceSettings, *, actor: Principal
) -> PurchaseAdviceSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="dat.purchase_advice.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def advice(session: AsyncSession) -> PurchaseAdvice:
    s = await get_settings(session)
    now = clock.now()
    today = await str_service.business_day(session, now)
    first = today - timedelta(days=s.window_days - 1)
    t0, _ = await str_service.day_bounds(session, first, today)

    stock = await gam.title_stock(session)
    wishes = await gam.wish_counts(session)
    unmet = await ops.unmet_by_title(session, first, today)
    recent = await gam.stat_placements(session, t0, now + timedelta(days=1))
    recent_plays: dict[uuid.UUID, int] = defaultdict(int)
    for p in recent:
        recent_plays[p.title_id] += 1

    restock = []
    buy = []
    for t in stock:
        w, u = wishes.get(t.title_id, 0), unmet.get(t.title_id, 0)
        if t.active_copies and t.arrival_status == "ARRIVED":
            n = recent_plays.get(t.title_id, 0)
            per = n / t.active_copies
            if per >= s.hot_plays_per_copy or u >= s.hot_unmet:
                restock.append(
                    RestockAdvice(
                        title_id=t.title_id,
                        name=t.name,
                        copies=t.active_copies,
                        plays=n,
                        plays_per_copy=round(per, 1),
                        unmet=u,
                        wishes=w,
                        score=round(per + u * UNMET_WEIGHT, 1),
                    )
                )
        elif not t.active_copies and t.arrival_status == "ARRIVED" and w + u >= s.buy_min_demand:
            buy.append(BuyAdvice(title_id=t.title_id, name=t.name, wishes=w, unmet=u, demand=w + u))
    restock.sort(key=lambda a: (-a.score, a.name))
    buy.sort(key=lambda a: (-a.demand, a.name))

    copies = await gam.purchase_copies(session)
    per_title: dict[uuid.UUID, int] = defaultdict(int)
    for c in copies:
        per_title[c.title_id] += 1
    last_play = await gam.last_placed_at(
        session, [c.copy_id for c in copies], now + timedelta(days=1)
    )
    last_rent = await gam.last_rented_at(session)
    cutoff = now - timedelta(days=s.idle_days)
    idle = []
    for c in copies:
        since = c.purchased_on or c.registered_at.astimezone(SHANGHAI).date()
        if since > today - timedelta(days=s.idle_days):
            continue
        lp, lr = last_play.get(c.copy_id), last_rent.get(c.copy_id)
        if (lp and lp >= cutoff) or (lr and lr >= cutoff):
            continue
        idle.append(
            IdleAdvice(
                copy_id=c.copy_id,
                code=c.code,
                title_id=c.title_id,
                name=c.title_name,
                purchase_price_fen=c.purchase_price_fen,
                since=since,
                last_played_at=lp,
                suggestion="可转卖多余的一盒" if per_title[c.title_id] > 1 else "可出租或下架",
            )
        )
    idle.sort(key=lambda a: (a.purchase_price_fen is None, -(a.purchase_price_fen or 0), a.code))
    return PurchaseAdvice(
        settings=s,
        window_first=first,
        window_last=today,
        restock=restock[:ADVICE_MAX],
        buy=buy[:ADVICE_MAX],
        idle=idle[:ADVICE_MAX],
    )
