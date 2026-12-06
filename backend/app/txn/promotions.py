"""自动优惠与优惠券的计算（纯函数，不访问数据库）。规则见 S10a spec §3、§4，billing-rules §3.2。

- 自动优惠按玩家计算：候选 = 会员权益 + 符合条件的自动优惠；互斥方案与叠加方案取更便宜的。
- 优惠券按订单计算：可用基数是各玩家的时长费净额，按净额比例分摊到玩家。
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, Strict, model_validator

from app.txn.pricing import SeatFee, _round

TIME_DISCOUNT = "TIME_DISCOUNT"
PACKAGE = "PACKAGE"
NEW_CUSTOMER = "NEW_CUSTOMER"
PROMOTION_KINDS = (PACKAGE, TIME_DISCOUNT, NEW_CUSTOMER)
BENEFIT = "BENEFIT"  # 会员权益（S5b 选出的卡），参与选择但不是 promotion 表的行
# 叠加时的计算顺序（billing-rules §3.2）
STACK_ORDER = (BENEFIT, PACKAGE, TIME_DISCOUNT, NEW_CUSTOMER)

AMOUNT_OFF = "AMOUNT_OFF"
PERCENT_OFF = "PERCENT_OFF"
HOURS = "HOURS"
COUPON_KINDS = (AMOUNT_OFF, PERCENT_OFF, HOURS)

Fen = Annotated[int, Strict(), Field(ge=0, le=10_000_000)]
PayPct = Annotated[int, Strict(), Field(ge=1, le=99)]
Weekday = Annotated[int, Strict(), Field(ge=1, le=7)]


class Conditions(BaseModel):
    """适用条件；留空 = 不限。dates 非空时只看日期，不看星期几。"""

    model_config = ConfigDict(extra="forbid")

    dates: list[date] = Field(default_factory=list, max_length=366)
    weekdays: list[Weekday] = Field(default_factory=list, max_length=7)
    day_types: list[Literal["WORKDAY", "HOLIDAY"]] = Field(default_factory=list, max_length=2)
    table_type_ids: list[str] = Field(default_factory=list, max_length=50)

    def day_ok(self, day: date, day_type: str) -> bool:
        if self.dates:
            if day not in self.dates:
                return False
        elif self.weekdays and day.isoweekday() not in self.weekdays:
            return False
        return not self.day_types or day_type in self.day_types

    def type_ok(self, table_type_id: str) -> bool:
        return not self.table_type_ids or table_type_id in self.table_type_ids


class TimeDiscountConfig(Conditions):
    mode: Literal["PERCENT", "SPECIAL"] = "PERCENT"
    pay_pct: PayPct | None = None
    special_hourly_fen: Fen | None = None

    @model_validator(mode="after")
    def _check(self) -> TimeDiscountConfig:
        if self.mode == "PERCENT" and self.pay_pct is None:
            raise ValueError("打折要填顾客付的百分比")
        if self.mode == "SPECIAL" and self.special_hourly_fen is None:
            raise ValueError("特价要填每小时价格")
        return self


class PackageConfig(Conditions):
    hours: Annotated[int, Strict(), Field(ge=1, le=24)]
    price_fen: Fen


class NewCustomerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["PERCENT", "AMOUNT"] = "PERCENT"
    pay_pct: PayPct | None = None
    off_fen: Annotated[int, Strict(), Field(ge=1, le=10_000_000)] | None = None

    @model_validator(mode="after")
    def _check(self) -> NewCustomerConfig:
        if self.mode == "PERCENT" and self.pay_pct is None:
            raise ValueError("打折要填顾客付的百分比")
        if self.mode == "AMOUNT" and self.off_fen is None:
            raise ValueError("立减要填金额")
        return self


PromotionConfig = TimeDiscountConfig | PackageConfig | NewCustomerConfig
_CONFIG_TYPES: dict[str, type[BaseModel]] = {
    TIME_DISCOUNT: TimeDiscountConfig,
    PACKAGE: PackageConfig,
    NEW_CUSTOMER: NewCustomerConfig,
}


def parse_promotion_config(kind: str, raw: dict[str, object]) -> PromotionConfig:
    return _CONFIG_TYPES[kind].model_validate(raw)  # type: ignore[return-value]


class CouponConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    threshold_fen: Fen = 0  # 满减门槛（0 = 无门槛）
    off_fen: Fen | None = None  # 满减金额
    pay_pct: PayPct | None = None  # 折扣：顾客付的百分比
    max_off_fen: Fen | None = None  # 折扣最多减多少（空 = 不限）
    hours: Annotated[int, Strict(), Field(ge=1, le=24)] | None = None  # 抵扣时长


def check_coupon_config(kind: str, cfg: CouponConfig) -> None:
    if kind == AMOUNT_OFF and not cfg.off_fen:
        raise ValueError("满减要填减多少")
    if kind == PERCENT_OFF and cfg.pay_pct is None:
        raise ValueError("折扣要填顾客付的百分比")
    if kind == HOURS and cfg.hours is None:
        raise ValueError("抵扣时长要填小时数")


@dataclass(frozen=True)
class SeatInput:
    """一个玩家的原价计算结果（与 benefits.PricedSeat 对应的必要字段）。"""

    fee: SeatFee
    day_type: str
    business_day: date
    type_ids: Sequence[str]  # 与 fee.segments 对齐
    new_customer: bool = False  # 绑定了用户且该用户还没有付清过时长费订单


@dataclass(frozen=True)
class Promo:
    """一条启用的自动优惠（报价时的快照）。"""

    id: str
    version: int
    kind: str
    name: str
    stackable: bool
    config: PromotionConfig
    valid_from: date | None = None
    valid_to: date | None = None


def _share_off(fee: SeatFee, pay: Sequence[Fraction]) -> Fraction:
    """正常时长费按各段权重分摊，第 i 段顾客付 pay[i]（0~1）时的优惠（不含加班）。"""
    weights = [f.minutes * f.hourly_fen for f in fee.segments]
    total_w = sum(weights)
    if total_w == 0:
        return Fraction(0)
    return sum(
        (
            fee.normal_fee * Fraction(w, total_w) * (1 - p)
            for w, p in zip(weights, pay, strict=True)
        ),
        start=Fraction(0),
    )


def raw_discount(promo: Promo, seat: SeatInput) -> int:
    """单独使用这条优惠时的优惠金额（分）；不适用时为 0。"""
    if promo.valid_from and seat.business_day < promo.valid_from:
        return 0
    if promo.valid_to and seat.business_day > promo.valid_to:
        return 0
    fee = seat.fee
    cfg = promo.config
    off = Fraction(0)
    if isinstance(cfg, TimeDiscountConfig):
        if not cfg.day_ok(seat.business_day, seat.day_type):
            return 0
        pay: list[Fraction] = []
        for seg, tid in zip(fee.segments, seat.type_ids, strict=True):
            if not cfg.type_ok(tid):
                pay.append(Fraction(1))
            elif cfg.mode == "PERCENT":
                assert cfg.pay_pct is not None
                pay.append(Fraction(cfg.pay_pct, 100))
            else:
                assert cfg.special_hourly_fen is not None
                ratio = (
                    Fraction(cfg.special_hourly_fen, seg.hourly_fen)
                    if seg.hourly_fen
                    else Fraction(1)
                )
                pay.append(min(ratio, Fraction(1)))
        off = _share_off(fee, pay)
    elif isinstance(cfg, PackageConfig):
        if not cfg.day_ok(seat.business_day, seat.day_type):
            return 0
        if not seat.type_ids or not all(cfg.type_ok(t) for t in seat.type_ids):
            return 0
        left = cfg.hours * 60
        weights = [f.minutes * f.hourly_fen for f in fee.segments]
        total_w = sum(weights)
        excess_w = 0
        for f in fee.segments:
            covered = min(left, f.minutes)
            left -= covered
            excess_w += (f.minutes - covered) * f.hourly_fen
        excess = fee.normal_fee * Fraction(excess_w, total_w) if total_w else Fraction(0)
        off = fee.normal_fee - (cfg.price_fen + excess)
    else:
        if not seat.new_customer:
            return 0
        if cfg.mode == "PERCENT":
            assert cfg.pay_pct is not None
            off = Fraction(fee.amount_fen * (100 - cfg.pay_pct), 100)
        else:
            assert cfg.off_fen is not None
            off = Fraction(cfg.off_fen)
    return max(0, min(_round(off), fee.amount_fen)) if off > 0 else 0


@dataclass(frozen=True)
class Candidate:
    kind: str  # BENEFIT 或自动优惠种类
    amount_fen: int  # 单独使用时的优惠
    stackable: bool
    ref: object = None  # 会员权益：Redemption；自动优惠：Promo
    fixed: bool = False  # 立减类（叠加时不按比例缩放）


@dataclass
class Choice:
    """一个玩家最终用上的优惠，按叠加顺序；amounts 与 items 对齐（每步四舍五入后的金额）。"""

    items: list[Candidate] = field(default_factory=list)
    amounts: list[int] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.amounts)


def _order(c: Candidate) -> int:
    return STACK_ORDER.index(c.kind)


def choose(amount_fen: int, candidates: Sequence[Candidate]) -> Choice:
    """互斥方案（最大的一项）与叠加方案（可叠加的、每种最多一项）取更便宜的；相同时取互斥。"""
    usable = [c for c in candidates if c.amount_fen > 0]
    if not usable or amount_fen <= 0:
        return Choice()
    single = max(usable, key=lambda c: (min(c.amount_fen, amount_fen), -_order(c)))
    best_single = Choice([single], [min(single.amount_fen, amount_fen)])

    per_kind: dict[str, Candidate] = {}
    for c in usable:
        if c.stackable and (c.kind not in per_kind or c.amount_fen > per_kind[c.kind].amount_fen):
            per_kind[c.kind] = c
    stack = sorted(per_kind.values(), key=_order)
    if len(stack) < 2:
        return best_single
    net = amount_fen
    stacked = Choice()
    for c in stack:
        if net <= 0:
            break
        cut = (
            min(c.amount_fen, net)
            if c.fixed
            else min(_round(Fraction(c.amount_fen * net, amount_fen)), net)
        )
        if cut <= 0:
            continue
        stacked.items.append(c)
        stacked.amounts.append(cut)
        net -= cut
    return stacked if stacked.total > best_single.total else best_single


# ---------- 优惠券 ----------


@dataclass(frozen=True)
class CouponSeat:
    """券计算用的一个玩家：时长费净额、计费分钟、已用优惠是否都可叠加、是否用过优惠。"""

    seat_id: str
    net_fen: int
    minutes: int
    discounted: bool
    all_stackable: bool


def coupon_cuts(
    kind: str, cfg: CouponConfig, stackable: bool, seats: Sequence[CouponSeat]
) -> dict[str, int]:
    """这张券在这张订单上各玩家分摊的优惠（空 = 不能用）。"""
    eligible = [
        s for s in seats if s.net_fen > 0 and (not s.discounted or (stackable and s.all_stackable))
    ]
    if not eligible:
        return {}
    if kind == HOURS:
        assert cfg.hours is not None

        def cover(s: CouponSeat) -> int:
            if s.minutes <= cfg.hours * 60:  # type: ignore[operator]
                return s.net_fen
            return _round(Fraction(s.net_fen * cfg.hours * 60, s.minutes))  # type: ignore[operator]

        best = max(eligible, key=cover)
        return {best.seat_id: cover(best)} if cover(best) > 0 else {}
    base = sum(s.net_fen for s in eligible)
    if kind == AMOUNT_OFF:
        assert cfg.off_fen is not None
        if base < cfg.threshold_fen:
            return {}
        off = min(cfg.off_fen, base)
    else:
        assert cfg.pay_pct is not None
        off = _round(Fraction(base * (100 - cfg.pay_pct), 100))
        if cfg.max_off_fen is not None:
            off = min(off, cfg.max_off_fen)
    if off <= 0:
        return {}
    cuts: dict[str, int] = {}
    left = off
    for i, s in enumerate(eligible):
        part = left if i == len(eligible) - 1 else _round(Fraction(off * s.net_fen, base))
        part = min(part, s.net_fen, left)
        cuts[s.seat_id] = part
        left -= part
    return {k: v for k, v in cuts.items() if v > 0}
