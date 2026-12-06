"""MBR 的请求 / 响应模型。金额一律整数分（Fen，严格整数）。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.auth import Reason
from app.core.money import Fen
from app.mbr.benefits import BenefitConfig, WalletSettings

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,32}$")]
Desc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 产品与权益版本 ----------


class ProductIn(BaseModel):
    code: Code
    name: Name
    price_fen: Fen
    sort: int = 0
    description: Desc | None = None
    benefit: BenefitConfig


class ProductUpdate(BaseModel):
    name: Name
    price_fen: Fen
    status: Literal["ON_SALE", "OFF_SALE"]
    sort: int = 0
    description: Desc | None = None
    version: int


class BenefitVersionOut(_Out):
    id: uuid.UUID
    version_no: int
    config: BenefitConfig
    created_at: datetime


class ProductOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    price_fen: int
    status: str
    sort: int
    description: str | None
    current_version_no: int
    benefit: BenefitConfig  # 当前（最新）权益版本
    benefit_version_id: uuid.UUID
    version: int


# ---------- 会员卡、学生资格、储值 ----------


class MembershipOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    benefit_version_id: uuid.UUID
    benefit: BenefitConfig
    valid_from_day: date
    valid_to_day: date
    status: str  # ACTIVE / SUSPENDED / REFUNDED
    state: str  # 推导：VALID 有效 / NOT_STARTED 未开始 / EXPIRED 已到期 / SUSPENDED / REFUNDED
    used_today: int
    suspended_reason: str | None


class StudentStatus(BaseModel):
    id: uuid.UUID | None
    valid: bool
    valid_to: date | None
    verified_at: datetime | None


class WalletOut(BaseModel):
    principal_fen: int
    bonus_fen: int
    total_fen: int


class LedgerOut(_Out):
    id: uuid.UUID
    type: str
    bucket: str
    amount_fen: int
    balance_after_fen: int
    ref_type: str | None
    ref_id: uuid.UUID | None
    reason: str | None
    created_at: datetime


class MemberPanel(BaseModel):
    """顾客自己（C-11）或店员扫码看到的会员面板。"""

    user_id: uuid.UUID
    user_code: str
    nickname: str | None
    business_day: date
    memberships: list[MembershipOut]
    wallet: WalletOut
    student: StudentStatus


class LookupIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class StudentVerifyIn(BaseModel):
    user_id: uuid.UUID
    valid_to: date


class ReasonIn(BaseModel):
    reason: Reason


class WalletAdjustIn(BaseModel):
    bucket: Literal["PRINCIPAL", "BONUS"]
    amount_fen: Fen
    reason: Reason


class WalletSettingsOut(WalletSettings):
    pass


# ---------- 给 TXN 的下单计划 ----------


class PurchasePlan(BaseModel):
    product_id: uuid.UUID
    benefit_version_id: uuid.UUID
    name: str
    price_fen: int


class TopupPlan(BaseModel):
    principal_fen: int
    bonus_fen: int


# ---------- 顾客分群与自动化运营（S13b，MBR-09/10） ----------

Stage = Literal["NEVER", "NEW", "ACTIVE", "DORMANT", "LOST"]
Segment = Literal["VALUE", "RETAIN", "POTENTIAL", "GENERAL", "NONE"]
MemberFilter = Literal["ALL", "MEMBER", "NON_MEMBER"]
Days = Annotated[int, Field(ge=1, le=730)]


class SegmentSettings(BaseModel):
    """分群阈值（配置 mbr.segments，S13b spec §3；全部是可配置占位）。"""

    window_days: Days = 180
    new_days: Days = 30
    active_days: Days = 30
    lost_days: Days = 90
    r_days: tuple[Days, Days] = (14, 45)
    f_days: tuple[Days, Days] = (6, 2)
    m_fen: tuple[Annotated[int, Field(ge=1)], Annotated[int, Field(ge=1)]] = (50000, 10000)

    @model_validator(mode="after")
    def _order(self) -> SegmentSettings:
        if self.active_days > self.lost_days:
            raise ValueError("活跃天数不能大于流失天数")
        if self.r_days[0] > self.r_days[1]:
            raise ValueError("R 的第一档天数不能大于第二档")
        if self.f_days[0] < self.f_days[1] or self.m_fen[0] < self.m_fen[1]:
            raise ValueError("F、M 的第一档不能小于第二档")
        return self


class StageCount(BaseModel):
    stage: Stage
    users: int
    members: int


class SegmentCount(BaseModel):
    segment: Segment
    users: int


class RfCell(BaseModel):
    r: int
    f: int
    users: int


class SegmentSummary(BaseModel):
    refreshed_at: datetime | None
    business_day: date | None
    total: int
    stages: list[StageCount]
    segments: list[SegmentCount]
    rf: list[RfCell]


class RefreshOut(SegmentSummary):
    triggered: int  # 本次执行的规则次数（含跳过）
    baseline: bool  # 这次是第一次刷新（只建基线，不触发）


class ProfileRow(BaseModel):
    user_id: uuid.UUID
    user_code: str
    nickname: str | None
    stage: Stage
    stage_since: date
    first_visit_day: date | None
    last_visit_day: date | None
    visit_days: int
    spend_fen: int
    r: int
    f: int
    m: int
    segment: Segment
    is_member: bool


Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
RuleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class AutomationRuleIn(BaseModel):
    name: RuleName
    stage: Stage
    member_filter: MemberFilter = "ALL"
    min_m: Annotated[int, Field(ge=0, le=3)] = 0
    coupon_template_id: uuid.UUID | None = None
    message: Message | None = None
    cooldown_days: Annotated[int, Field(ge=1, le=365)] = 90

    @model_validator(mode="after")
    def _action(self) -> AutomationRuleIn:
        if self.coupon_template_id is None and not self.message:
            raise ValueError("发券和消息至少要有一个")
        return self


class AutomationRuleUpdate(AutomationRuleIn):
    active: bool
    version: int


class AutomationRuleOut(_Out):
    id: uuid.UUID
    name: str
    stage: Stage
    member_filter: MemberFilter
    min_m: int
    coupon_template_id: uuid.UUID | None
    message: str | None
    cooldown_days: int
    active: bool
    created_at: datetime
    version: int
    audience: int = 0  # 当前处在该阶段且符合条件的人数（参考）


class AutomationRunOut(BaseModel):
    id: uuid.UUID
    rule_id: uuid.UUID
    rule_name: str
    user_code: str | None
    stage: Stage
    run_day: date
    status: Literal["DONE", "SKIPPED"]
    coupon_id: uuid.UUID | None
    notified: bool
    reason: str | None
    created_at: datetime
