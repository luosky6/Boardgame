"""报价时的会员权益阶段与付清后的会员处理（S5b spec §4.3、§4.5）。

- 选卡：每个玩家在候选会员卡里选优惠最大的一张（默认互斥，一个玩家只用一张）。
- 会员价按谁算（配置 txn.member_pricing）：SEAT_USER 按玩家绑定的用户；PAYER 按付款人。
- 付清时（同一事务）同步调用 MBR：开通会员卡、充值入账、写核销。
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.ids import new_id
from app.core.store import current_store_id
from app.mbr import service as mbr
from app.plt.service import audit, config
from app.txn.models import (
    LINE_MEMBERSHIP,
    LINE_REDEMPTION,
    LINE_SEAT_TIME,
    LINE_TOPUP,
    SRC_MEMBERSHIP,
    SRC_TOPUP,
    TIME_SOURCES,
    FirstTimeOrder,
    OrderLine,
    SalesOrder,
)
from app.txn.pricing import SeatFee, benefit_amount
from app.txn.service import coupons

MEMBER_PRICING_KEY = "txn.member_pricing"


class MemberPricing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identity: Literal["SEAT_USER", "PAYER"] = "SEAT_USER"


async def get_member_pricing(session: AsyncSession) -> MemberPricing:
    value = await config.get(session, MEMBER_PRICING_KEY)
    return MemberPricing.model_validate(value) if value else MemberPricing()


async def put_member_pricing(
    session: AsyncSession, data: MemberPricing, *, actor: Principal
) -> MemberPricing:
    before = await get_member_pricing(session)
    await config.publish(
        session,
        MEMBER_PRICING_KEY,
        data.model_dump(),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.member_pricing",
        target_type="config",
        target_id=MEMBER_PRICING_KEY,
        before=before.model_dump(),
        after=data.model_dump(),
    )
    return data


@dataclass
class PricedSeat:
    """一个玩家的原价计算结果（orders._price_item 产出）。"""

    seat_id: uuid.UUID
    label: str
    user_id: uuid.UUID | None
    fee: SeatFee
    day_type: str
    business_day: date
    type_ids: list[str]  # 与 fee.segments 对齐的桌型 ID


@dataclass
class Redemption:
    seat_id: uuid.UUID
    amount_fen: int
    description: str
    snapshot: dict[str, Any] = field(default_factory=dict)
    desc_code: str = "MEMBER_PRICE"
    desc_params: dict[str, Any] = field(default_factory=dict)


def _evaluate(
    seat: PricedSeat, card: mbr.MemberBenefit, *, only_discount: bool
) -> tuple[int, list[int], int]:
    pcts = []
    for tid in seat.type_ids:
        rule = card.config.rule(seat.day_type, tid)
        pcts.append(100 if only_discount and rule.mode == "FREE" else rule.pay_pct)
    ot = pcts[-1] if card.config.include_overtime else 100
    return benefit_amount(seat.fee, pcts, ot), pcts, ot


async def apply_benefits(
    session: AsyncSession, seats: list[PricedSeat], *, payer_user_id: uuid.UUID | None
) -> list[Redemption | None]:
    """为每个玩家选卡，返回与 seats 对齐的优惠（没有则 None）。"""
    mode = (await get_member_pricing(session)).identity
    cache: dict[tuple[uuid.UUID, date], list[mbr.MemberBenefit]] = {}
    counts: dict[tuple[uuid.UUID, date], int] = {}

    async def cards(user_id: uuid.UUID, day: date) -> list[mbr.MemberBenefit]:
        if (user_id, day) not in cache:
            found = await mbr.benefits_for(session, user_id, day)
            cache[(user_id, day)] = found
            used = await mbr.redemption_counts(session, [c.membership_id for c in found], day)
            for c in found:
                counts[(c.membership_id, day)] = used.get(c.membership_id, 0)
        return cache[(user_id, day)]

    out: list[Redemption | None] = []
    for seat in seats:
        owner: uuid.UUID | None
        if mode == "PAYER" and payer_user_id is not None:
            owner, others = payer_user_id, seat.user_id != payer_user_id
        else:
            owner, others = seat.user_id, False
        best: tuple[int, mbr.MemberBenefit, list[int], int] | None = None
        if owner is not None:
            for card in await cards(owner, seat.business_day):
                if others and not card.config.discount_for_others:
                    continue
                limit = card.config.daily_limit
                if limit is not None and counts[(card.membership_id, seat.business_day)] >= limit:
                    continue
                amount, pcts, ot = _evaluate(seat, card, only_discount=others)
                if amount > 0 and (best is None or amount > best[0]):
                    best = (amount, card, pcts, ot)
        if best is None:
            out.append(None)
            continue
        amount, card, pcts, ot = best
        counts[(card.membership_id, seat.business_day)] += 1
        out.append(
            Redemption(
                seat_id=seat.seat_id,
                amount_fen=amount,
                description=f"{seat.label} 会员优惠（{card.product_name}）",
                desc_params={"label": seat.label, "plan": card.product_name},
                snapshot={
                    "membership_id": str(card.membership_id),
                    "benefit_version_id": str(card.benefit_version_id),
                    "seat_id": str(seat.seat_id),
                    "business_day": seat.business_day.isoformat(),
                    "day_type": seat.day_type,
                    "pay_pcts": pcts,
                    "overtime_pay_pct": ot,
                    "stackable": card.config.stackable,
                    "for_others": others,
                    "identity": mode,
                },
            )
        )
    return out


def owner_of(
    mode: str, seat_user_id: uuid.UUID | None, payer_user_id: uuid.UUID | None
) -> tuple[uuid.UUID | None, bool]:
    """会员价按谁算：返回（用谁的会员卡，是否算"替别人付款"）。"""
    if mode == "PAYER" and payer_user_id is not None:
        return payer_user_id, seat_user_id != payer_user_id
    return seat_user_id, False


async def product_discount(
    session: AsyncSession, owner: uuid.UUID, day: date, *, others: bool
) -> tuple[int, mbr.MemberBenefit] | None:
    """会员商品折扣（S5c spec §4.3）：有效卡中最低的商品折扣；不占每日次数。"""
    best: tuple[int, mbr.MemberBenefit] | None = None
    for card in await mbr.benefits_for(session, owner, day):
        if others and not card.config.discount_for_others:
            continue
        pct = card.config.product_discount_pct
        if pct < 100 and (best is None or pct < best[0]):
            best = (pct, card)
    return best


async def on_paid(session: AsyncSession, order: SalesOrder, *, actor: Principal) -> None:
    """订单付清后的会员处理，与付清在同一事务（plan §1）。重复调用安全。"""
    if order.source_type not in (SRC_MEMBERSHIP, SRC_TOPUP, *TIME_SOURCES):
        return
    lines = list(
        (await session.execute(select(OrderLine).where(OrderLine.order_id == order.id))).scalars()
    )
    if order.source_type == SRC_MEMBERSHIP:
        line = next(x for x in lines if x.kind == LINE_MEMBERSHIP)
        assert order.bill_to_user_id is not None
        await mbr.activate_from_order(
            session,
            user_id=order.bill_to_user_id,
            product_id=uuid.UUID(line.snapshot["product_id"]),
            benefit_version_id=uuid.UUID(line.snapshot["benefit_version_id"]),
            order_id=order.id,
            actor=actor,
        )
    elif order.source_type == SRC_TOPUP:
        line = next(x for x in lines if x.kind == LINE_TOPUP)
        assert order.bill_to_user_id is not None
        await mbr.credit_topup(
            session,
            user_id=order.bill_to_user_id,
            order_id=order.id,
            principal_fen=int(line.snapshot["principal_fen"]),
            bonus_fen=int(line.snapshot["bonus_fen"]),
            actor=actor,
        )
    else:
        items = [
            mbr.RedemptionIn(
                membership_id=uuid.UUID(x.snapshot["membership_id"]),
                seat_id=uuid.UUID(x.snapshot["seat_id"]),
                business_day=date.fromisoformat(x.snapshot["business_day"]),
                amount_fen=-x.amount_fen,
            )
            for x in lines
            if x.kind == LINE_REDEMPTION
        ]
        if items:
            await mbr.record_redemptions(session, order.id, items, actor=actor)
        await coupons.use(session, order, actor=actor)
        await _mark_first_time(session, order, lines)


async def _mark_first_time(
    session: AsyncSession, order: SalesOrder, lines: list[OrderLine]
) -> None:
    """时长费订单付清：订单里绑定了用户的玩家不再是新客（S10a spec §3.1）。幂等。"""
    users = {
        str(x.snapshot["user_id"])
        for x in lines
        if x.kind == LINE_SEAT_TIME and x.snapshot.get("user_id")
    }
    for u in sorted(users):
        await session.execute(
            pg_insert(FirstTimeOrder)
            .values(
                id=new_id(),
                store_id=order.store_id,
                user_id=uuid.UUID(u),
                order_id=order.id,
                paid_at=order.paid_at or clock.now(),
            )
            .on_conflict_do_nothing(constraint="uq_first_time_order_user")
        )
