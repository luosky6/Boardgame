"""权益版本与储值规则的配置结构（membership-rules §4，S5b spec §4.1、§4.6）。

两者都存成 jsonb，用 Pydantic 严格校验；结构变化时提升 schema_version。
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, Strict, model_validator

Pct = Annotated[int, Strict(), Field(ge=1, le=100)]
PositiveFen = Annotated[int, Strict(), Field(gt=0)]
NonNegFen = Annotated[int, Strict(), Field(ge=0)]

FREE = "FREE"
DISCOUNT = "DISCOUNT"
NONE = "NONE"


class TimeRule(BaseModel):
    """时长费规则：FREE 免时长费 / DISCOUNT 打折（rate_pct = 实付比例，90 = 9 折）/ NONE 不适用。"""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["FREE", "DISCOUNT", "NONE"] = "NONE"
    rate_pct: Annotated[int, Strict(), Field(ge=1, le=99)] | None = None

    @model_validator(mode="after")
    def _rate(self) -> TimeRule:
        if self.mode == DISCOUNT and self.rate_pct is None:
            raise ValueError("打折规则必须填折扣率")
        if self.mode != DISCOUNT:
            self.rate_pct = None
        return self

    @property
    def pay_pct(self) -> int:
        """顾客需要付的百分比：免费 0，不适用 100。"""
        if self.mode == FREE:
            return 0
        if self.mode == DISCOUNT:
            assert self.rate_pct is not None
            return self.rate_pct
        return 100


class DayRules(BaseModel):
    """一个日类型的规则：默认规则，可按桌型 ID 覆盖。"""

    model_config = ConfigDict(extra="forbid")

    default: TimeRule = Field(default_factory=TimeRule)
    by_table_type: dict[str, TimeRule] = Field(default_factory=dict)


class BenefitConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    valid_days: Annotated[int, Strict(), Field(ge=1, le=3660)]
    requires_student: bool = False
    time_rules: dict[Literal["WORKDAY", "HOLIDAY"], DayRules] = Field(default_factory=dict)
    include_overtime: bool = False
    daily_limit: Annotated[int, Strict(), Field(ge=1, le=99)] | None = None
    discount_for_others: bool = False
    product_discount_pct: Pct = 100
    stackable: bool = False

    def rule(self, day_type: str, table_type_id: str) -> TimeRule:
        day = self.time_rules.get(day_type)  # type: ignore[call-overload]
        if day is None:
            return TimeRule()
        return day.by_table_type.get(table_type_id, day.default)

    def has_free(self) -> bool:
        return any(
            r.mode == FREE
            for d in self.time_rules.values()
            for r in (d.default, *d.by_table_type.values())
        )


class Tier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_fen: PositiveFen
    bonus_fen: NonNegFen = 0


class WalletSettings(BaseModel):
    """储值规则（plt 配置 key = mbr.wallet）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    tiers: Annotated[list[Tier], Field(max_length=20)] = Field(default_factory=list)
    allow_custom: bool = False
    custom_min_fen: PositiveFen = 100
    custom_max_fen: PositiveFen = 500000
    pay_discount_pct: Pct = 100
    deduct_order: Literal["PROPORTIONAL", "PRINCIPAL_FIRST", "BONUS_FIRST"] = "PROPORTIONAL"

    @model_validator(mode="after")
    def _check(self) -> WalletSettings:
        amounts = [t.amount_fen for t in self.tiers]
        if len(set(amounts)) != len(amounts):
            raise ValueError("充值档位金额不能重复")
        if self.custom_min_fen > self.custom_max_fen:
            raise ValueError("自定义金额的最低值不能大于最高值")
        self.tiers = sorted(self.tiers, key=lambda t: t.amount_fen)
        return self
