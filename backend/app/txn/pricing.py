"""价格配置与计费引擎（纯函数，不访问数据库）。规则见 docs/domain/billing-rules.md §2。

- 金额一律整数分；按分钟折算用有理数精确计算，每个玩家一行只在最后四舍五入一次。
- 计费分钟按整分钟：各时刻相对第一段开始时刻向下取整到分钟，分段分钟数相加等于总分钟数。
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, Strict, model_validator

WORKDAY = "WORKDAY"
HOLIDAY = "HOLIDAY"
DAY_TYPES = (WORKDAY, HOLIDAY)

NonNegFen = Annotated[int, Strict(), Field(ge=0)]
Minutes = Annotated[int, Strict(), Field(ge=0, le=24 * 60)]


class Rate(BaseModel):
    """一个（日类型 × 桌型）的每小时单价和当日封顶（空 = 不封顶）。"""

    model_config = ConfigDict(extra="forbid")

    hourly_fen: NonNegFen
    cap_fen: NonNegFen | None = None


class Rounding(BaseModel):
    """超出起步后的取整：MINUTE 按分钟折算；BLOCK 按 block_minutes 向上取整。两者都有宽限分钟。"""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["MINUTE", "BLOCK"] = "MINUTE"
    block_minutes: Annotated[int, Strict(), Field(ge=1, le=240)] = 30
    grace_minutes: Annotated[int, Strict(), Field(ge=0, le=120)] = 0

    @model_validator(mode="after")
    def _grace_in_block(self) -> Rounding:
        if self.mode == "BLOCK" and self.grace_minutes >= self.block_minutes:
            raise ValueError("宽限分钟必须小于取整块的分钟数")
        return self


class Overtime(BaseModel):
    """打烊之后的加班费。

    NONE 不单独计价（按正常时长算）；HOURLY 每小时单价；FIXED 一次性固定加收。
    """

    model_config = ConfigDict(extra="forbid")

    mode: Literal["NONE", "HOURLY", "FIXED"] = "NONE"
    hourly_fen: NonNegFen = 0
    fixed_fen: NonNegFen = 0


class PricingConfig(BaseModel):
    """价格版本的 config（jsonb）。rates[日类型][桌型 ID] = Rate。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    start_minutes: Minutes = 0
    rounding: Rounding = Field(default_factory=Rounding)
    overtime: Overtime = Field(default_factory=Overtime)
    rates: dict[Literal["WORKDAY", "HOLIDAY"], dict[str, Rate]] = Field(default_factory=dict)

    def rate(self, day_type: str, table_type_id: str) -> Rate | None:
        return self.rates.get(day_type, {}).get(table_type_id)  # type: ignore[call-overload]

    def missing(self, table_type_ids: list[str]) -> list[tuple[str, str]]:
        """发布前检查：哪些（日类型, 桌型）没配单价。"""
        return [(d, t) for d in DAY_TYPES for t in table_type_ids if self.rate(d, t) is None]


def day_type_of(day: date, holidays: dict[date, str]) -> str:
    """节假日日历优先；否则周六、周日为 HOLIDAY（billing-rules §2.1）。"""
    if day in holidays:
        return holidays[day]
    return HOLIDAY if day.weekday() >= 5 else WORKDAY


class PricingError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Segment:
    """玩家在一种桌型上的一段时长（换桌切段，R23 计时不中断）。"""

    table_type_id: str
    start: datetime
    end: datetime


@dataclass
class SegmentFee:
    table_type_id: str
    minutes: int  # 计费分钟（含起步补足 / 取整调整）
    actual_minutes: int  # 实际分钟
    hourly_fen: int


@dataclass
class SeatFee:
    """一个玩家的时长费明细（订单行快照）。"""

    day_type: str
    actual_minutes: int  # 正常时长实际分钟
    billed_minutes: int  # 正常时长计费分钟
    overtime_minutes: int
    segments: list[SegmentFee] = field(default_factory=list)
    normal_fee: Fraction = Fraction(0)
    cap_fen: int | None = None
    capped: bool = False
    overtime_fen: Fraction = Fraction(0)
    amount_fen: int = 0

    def snapshot(self) -> dict[str, object]:
        return {
            "day_type": self.day_type,
            "actual_minutes": self.actual_minutes,
            "billed_minutes": self.billed_minutes,
            "overtime_minutes": self.overtime_minutes,
            "segments": [
                {
                    "table_type_id": s.table_type_id,
                    "minutes": s.minutes,
                    "actual_minutes": s.actual_minutes,
                    "hourly_fen": s.hourly_fen,
                }
                for s in self.segments
            ],
            "cap_fen": self.cap_fen,
            "capped": self.capped,
            "overtime_fen": str(self.overtime_fen),
        }


def _round(value: Fraction) -> int:
    floor = value.numerator // value.denominator
    return floor + (1 if value - floor >= Fraction(1, 2) else 0)


def _billed_excess(excess: int, rounding: Rounding) -> int:
    if rounding.mode == "MINUTE":
        return 0 if excess < rounding.grace_minutes else excess
    remainder = excess % rounding.block_minutes
    if remainder == 0:
        return excess
    if remainder < rounding.grace_minutes:
        return excess - remainder
    return excess + rounding.block_minutes - remainder


def seat_fee(
    segments: list[Segment],
    *,
    config: PricingConfig,
    day_type: str,
    close_at: datetime | None,
) -> SeatFee:
    """一个玩家的时长费（billing-rules §2.2 第 2~6 步）。

    - close_at：营业日的打烊时刻；None 表示当天不营业，没有加班。
    - 只有加班时长、没有正常时长时不收起步（打烊后才登记的玩家只算加班）。
    """
    if not segments:
        raise PricingError("玩家没有计费时段")
    segments = sorted(segments, key=lambda s: s.start)
    origin = segments[0].start

    def minute(t: datetime) -> int:
        return int((t - origin).total_seconds() // 60)

    split = config.overtime.mode != "NONE" and close_at is not None
    fees: list[SegmentFee] = []
    overtime = 0
    for seg in segments:
        if seg.end < seg.start:
            raise PricingError("计费截止时间早于开始时间")
        rate = config.rate(day_type, seg.table_type_id)
        if rate is None:
            raise PricingError("当前价格版本缺少这种桌型的单价")
        normal_end = min(seg.end, close_at) if split and close_at is not None else seg.end
        normal_end = max(normal_end, seg.start)
        n = minute(normal_end) - minute(seg.start)
        if split:
            overtime += minute(seg.end) - minute(normal_end)
        fees.append(SegmentFee(seg.table_type_id, n, n, rate.hourly_fen))

    actual = sum(f.minutes for f in fees)
    result = SeatFee(
        day_type=day_type, actual_minutes=actual, billed_minutes=actual, overtime_minutes=overtime
    )
    if actual > 0 or overtime == 0:
        if actual < config.start_minutes:
            fees[0].minutes += config.start_minutes - actual  # 起步补足计入第一段
        else:
            delta = _billed_excess(actual - config.start_minutes, config.rounding) - (
                actual - config.start_minutes
            )
            if delta >= 0:
                fees[-1].minutes += delta  # 取整补足计入最后一段
            else:
                for f in reversed(fees):  # 宽限舍去：从最后一段往前扣
                    cut = min(f.minutes, -delta)
                    f.minutes -= cut
                    delta += cut
                    if delta == 0:
                        break
    result.billed_minutes = sum(f.minutes for f in fees)
    result.segments = fees
    result.normal_fee = sum(
        (Fraction(f.minutes * f.hourly_fen, 60) for f in fees), start=Fraction(0)
    )

    caps = [config.rate(day_type, f.table_type_id) for f in fees if f.actual_minutes or f.minutes]
    cap_values = [r.cap_fen for r in caps if r is not None]
    if caps and len(cap_values) == len(caps) and all(c is not None for c in cap_values):
        result.cap_fen = max(c for c in cap_values if c is not None)
        if result.normal_fee > result.cap_fen:
            result.normal_fee = Fraction(result.cap_fen)
            result.capped = True

    if overtime > 0:
        if config.overtime.mode == "HOURLY":
            result.overtime_fen = Fraction(overtime * config.overtime.hourly_fen, 60)
        elif config.overtime.mode == "FIXED":
            result.overtime_fen = Fraction(config.overtime.fixed_fen)
    result.amount_fen = _round(result.normal_fee + result.overtime_fen)
    return result


def benefit_amount(fee: SeatFee, pay_pcts: list[int], overtime_pay_pct: int) -> int:
    """会员权益的优惠金额（S5b spec §4.5 第 2 步）。

    - pay_pcts[i]：第 i 段顾客要付的百分比（免费 0、不适用 100、9 折 90），与 fee.segments 对齐。
    - 正常时长费（封顶之后）按各段"分钟 × 单价"的占比分到各段，再分别套用规则。
    - 加班费按 overtime_pay_pct 优惠（不含加班时传 100）。
    - 合计只舍入一次，不超过该玩家的时长费。
    """
    if len(pay_pcts) != len(fee.segments):
        raise ValueError("pay_pcts 必须与分段一一对应")
    weights = [f.minutes * f.hourly_fen for f in fee.segments]
    total_w = sum(weights)
    off = Fraction(0)
    if total_w > 0:
        for w, pct in zip(weights, pay_pcts, strict=True):
            off += fee.normal_fee * Fraction(w, total_w) * Fraction(100 - pct, 100)
    off += fee.overtime_fen * Fraction(100 - overtime_pay_pct, 100)
    return min(_round(off), fee.amount_fen)
