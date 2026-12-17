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
    reason_code: str | None = None  # 跳过原因的错误码；旧记录为空
    created_at: datetime


# ---------- 积分与徽章（S18，MBR-11 / MBR-12） ----------

ExpiryMode = Literal["ROLLING", "YEAR_END", "NEVER"]
BadgeKind = Literal["TITLES_PLAYED", "VISITS", "MECHANIC", "RATINGS"]


class PointsSettings(BaseModel):
    """积分规则（配置 mbr.points）。默认全部关闭；改规则不影响已发放的积分。"""

    enabled: bool = False
    spend_enabled: bool = True
    spend_per_yuan: int = Field(default=1, ge=1, le=100)  # 每 1 元得几分，不足 1 元舍去
    visit_enabled: bool = True
    visit_points: int = Field(default=10, ge=1, le=10000)  # 每营业日首次绑定
    rating_enabled: bool = True
    rating_points: int = Field(default=5, ge=1, le=10000)  # 每个作品首次打分
    rating_daily_limit: int = Field(default=3, ge=1, le=100)
    referral_enabled: bool = True
    referral_points: int = Field(default=50, ge=1, le=100000)
    expiry_mode: ExpiryMode = "ROLLING"
    expiry_months: int = Field(default=12, ge=1, le=120)
    redeem_hold_days: int = Field(default=7, ge=1, le=90)  # 商品兑换单保留天数
    expiring_days: int = Field(default=30, ge=1, le=90)  # S23：积分「即将过期」提醒窗口（天）


class BadgeDef(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9_]{2,32}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    kind: BadgeKind
    # 分三级（铜、银、金）：threshold 是一级门槛；二级、三级可选，必须逐级变大；只设一级就是单级徽章
    threshold: int = Field(ge=1, le=10000)
    threshold_2: int | None = Field(default=None, ge=2, le=10000)
    threshold_3: int | None = Field(default=None, ge=3, le=10000)
    mechanic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    # 徽章素材名（packages/badge-art）；空或前端不认识时按类型用默认素材
    icon: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,23}$")] | None = None
    active: bool = False

    @property
    def thresholds(self) -> list[int]:
        return [t for t in (self.threshold, self.threshold_2, self.threshold_3) if t]

    @model_validator(mode="after")
    def _mechanic(self) -> BadgeDef:
        if self.threshold_3 and not self.threshold_2:
            raise ValueError("要先设二级门槛，才能设三级门槛")
        ts = self.thresholds
        if any(b <= a for a, b in zip(ts, ts[1:], strict=False)):
            raise ValueError("各级门槛必须逐级变大")
        if self.kind != "MECHANIC":
            self.mechanic = None
        elif self.active and not self.mechanic:
            raise ValueError("机制类徽章上架前要先选机制")
        return self


class BadgeSettings(BaseModel):
    """徽章定义（配置 mbr.badges）。达成后永久保留，改门槛或下架不收回。"""

    badges: list[BadgeDef] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _unique(self) -> BadgeSettings:
        codes = [b.code for b in self.badges]
        if len(codes) != len(set(codes)):
            raise ValueError("徽章编号不能重复")
        return self


class PointsSummary(BaseModel):
    enabled: bool
    balance: int
    expiring_soon: int  # expiring_days 天内将过期
    expiring_days: int  # 当前「即将过期」窗口（天，来自 mbr.points）
    next_expire_at: datetime | None
    invite_code: str  # 邀请链接参数 ref（本人用户编号）
    rules: PointsSettings


class PointsLedgerOut(_Out):
    id: uuid.UUID
    kind: str
    delta: int
    balance_after: int
    note: str | None
    created_at: datetime


class RewardIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    cost: int = Field(ge=1, le=1_000_000)
    kind: Literal["COUPON", "PRODUCT"]
    coupon_template_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    stock: int | None = Field(default=None, ge=0, le=100000)  # 空 = 不限
    per_user_limit: int | None = Field(default=None, ge=1, le=1000)  # 空 = 不限
    active: bool = True
    sort: int = Field(default=0, ge=0, le=9999)

    @model_validator(mode="after")
    def _target(self) -> RewardIn:
        if self.kind == "COUPON":
            if self.coupon_template_id is None:
                raise ValueError("优惠券类兑换项要选券模板")
            self.product_id = None
        else:
            if self.product_id is None:
                raise ValueError("商品类兑换项要选商品")
            self.coupon_template_id = None
        return self


class RewardOut(_Out):
    id: uuid.UUID
    name: str
    cost: int
    kind: str
    coupon_template_id: uuid.UUID | None
    product_id: uuid.UUID | None
    target_name: str | None = None  # 券模板名或商品名
    stock: int | None
    per_user_limit: int | None
    active: bool
    sort: int
    version: int


class RedeemIn(BaseModel):
    reward_id: uuid.UUID


class RedemptionOut(_Out):
    id: uuid.UUID
    reward_id: uuid.UUID
    name: str
    kind: str
    cost: int
    code: str | None
    status: str
    coupon_id: uuid.UUID | None
    expires_at: datetime | None
    created_at: datetime
    closed_at: datetime | None


class StaffRedemptionOut(RedemptionOut):
    user_code: str | None = None
    user_nickname: str | None = None


class BadgeOut(BaseModel):
    code: str
    name: str
    description: str
    kind: str
    # 下一级的门槛；已到最高级时是最高级门槛（进度条按 progress / threshold 画）
    threshold: int
    thresholds: list[int]  # 各级门槛，一级在前
    tier: int  # 已获得的最高级别，0 = 未获得
    mechanic: str | None
    icon: str | None = None
    progress: int  # 当前进度，不超过最高级门槛
    awarded_at: datetime | None  # 第一次获得（一级）的时间
    tier_awarded_at: datetime | None  # 升到当前级别的时间


class PointsAdjustIn(BaseModel):
    delta: int = Field(ge=-1_000_000, le=1_000_000)
    reason: Reason

    @model_validator(mode="after")
    def _non_zero(self) -> PointsAdjustIn:
        if self.delta == 0:
            raise ValueError("调整数不能为 0")
        return self


class UserPointsOut(BaseModel):
    balance: int
    expiring_soon: int
    expiring_days: int  # 即将过期的统计窗口（mbr.points.expiring_days）
    items: list[PointsLedgerOut]
    badges: list[BadgeOut]
