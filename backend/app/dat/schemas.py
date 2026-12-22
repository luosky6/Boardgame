"""DAT 接口的请求和响应模型（S9a spec §3~§6）。比率为 0~1 的小数，分母为 0 时为 null。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.txn.service import DailyReport, HourRevenue

TableState = Literal["FREE", "BUSY", "CHECKOUT", "MAINTENANCE"]
App = Literal["miniapp-customer", "miniapp-staff", "admin-web"]
Entry = Literal["qr", "nfc", "share", "tab", "notification", "direct"]

# tracking.md §3
EVENT_NAMES = frozenset(
    {
        "page_view",
        "scan_open",
        "bind_confirm_click",
        "order_pay_click",
        "coupon_select",
        "game_search",
        "game_detail_view",
        "wishlist_toggle",
        "placement_start",
        "service_call_click",
        "reservation_start",
        "party_join_click",
        "membership_view",
        "topup_view",
        "report_share",
        "staff_action",
        "channel_open",  # S13a：通过渠道链接打开（props.channel）
        "title_rate",  # S16：顾客打分（props.title_id、stars，0 为撤销）
    }
)


class MetricDef(BaseModel):
    code: str
    version: int
    name: str
    category: str
    unit: str
    definition: str
    sources: list[str]
    effective_from: date
    current: bool


# ---------- 店铺状况 ----------


class LiveTable(BaseModel):
    table_id: uuid.UUID
    code: str
    capacity: int
    state: TableState
    players: int


class Live(BaseModel):
    server_time: datetime
    tables: list[LiveTable]
    by_state: dict[str, int]
    live_billing: int
    live_tickets: int
    tickets_open: int
    tickets_in_progress: int
    live_exceptions: int
    live_reshelve: int


class CurvePoint(BaseModel):
    at: datetime
    value: int


class DayCount(BaseModel):
    day: date
    count: int


class Money(BaseModel):
    report: DailyReport  # TXN 收入日报的区间合计
    discounts: int  # 优惠合计（≤ 0）
    topup: int
    debt_outstanding: int  # 当前值，不随区间变
    wallet_balance: int
    revenue_hourly: list[HourRevenue] | None = (
        None  # 只在单个营业日时给：每小时经营收入（不含会员卡摊销）
    )


class Traffic(BaseModel):
    visits: int
    customers: int
    bind_rate: float | None
    new_customers: int
    member_share: float | None
    stay_avg_minutes: float | None
    stay_median_minutes: float | None
    open_hours: float
    table_util: float | None
    seat_util: float | None
    avg_concurrent: float | None
    curve: list[CurvePoint] | None  # 只在单个营业日时给
    daily_visits: list[DayCount]


class TitleRow(BaseModel):
    title_id: uuid.UUID
    name: str
    placements: int
    hours: float


class IdleCopy(BaseModel):
    copy_id: uuid.UUID
    code: str
    title_name: str
    last_placed_at: datetime | None


class Games(BaseModel):
    placements: int
    available_copies: int
    turnover: float | None
    top_titles: list[TitleRow]
    idle_days: int
    idle_count: int
    idle_copies: list[IdleCopy]  # 前 50 条
    reshelve_avg_minutes: float | None


class Quality(BaseModel):
    correction_rate: float | None
    provisional_seats: int
    placement_coverage: float | None
    table_sessions: int


class Period(BaseModel):
    start: date
    end: date
    money: Money
    traffic: Traffic
    games: Games
    quality: Quality


class Overview(BaseModel):
    current: Period
    previous: Period


# ---------- 埋点 ----------


class TrackEventIn(BaseModel):
    """单条埋点的严格校验；不通过的这条丢弃，不影响同批其他条。"""

    id: uuid.UUID
    event_name: str
    occurred_at: datetime
    client_id: str = Field(min_length=1, max_length=64)
    app: App
    page_id: str | None = Field(default=None, max_length=16)
    entry: Entry | None = None
    props: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    app_version: str | None = Field(default=None, max_length=32)


class TrackIn(BaseModel):
    events: list[dict[str, object]] = Field(max_length=50)


class TrackOut(BaseModel):
    accepted: int
    dropped: int


class AnalyticsRow(BaseModel):
    app: str
    event_name: str
    page_id: str
    events: int
    clients: int


class AnalyticsOut(BaseModel):
    start: date
    end: date
    rows: list[AnalyticsRow]
    total_events: int


class DatSettings(BaseModel):
    analytics_retention_months: int = Field(default=13, ge=1, le=60)
    # 数据质量阈值（S9c spec §3.3）
    long_seat_hours: int = Field(default=12, ge=1, le=72)
    skew_alert_ratio: float = Field(default=0.05, gt=0, le=1)
    backup_stale_hours: int = Field(default=36, ge=1, le=24 * 30)
    # 经营预测（DAT-10，docs/data/forecast.md §3；◐ 可配置占位）
    forecast_weeks: int = Field(default=8, ge=2, le=26)
    forecast_min_samples: int = Field(default=3, ge=1, le=10)
    forecast_weather: bool = True
    forecast_weather_min_days: int = Field(default=5, ge=2, le=30)
    forecast_weather_cap: float = Field(default=0.3, ge=0, le=0.5)
    # S23：导出、数据质量、预测的最长日期范围（天）；渠道码在小程序本机保留天数
    range_max_days: int = Field(default=31, ge=1, le=92)
    channel_keep_days: int = Field(default=7, ge=1, le=30)
    # S23 收尾：外部因素报表、天气列表的最长日期范围（天）
    external_report_max_days: int = Field(default=366, ge=1, le=731)


class DatPublicSettings(BaseModel):
    """不需要登录的公开设置（小程序启动时读取一次）。"""

    channel_keep_days: int


# ---------- 个人数据（S9b） ----------

Slot = Literal["AFTERNOON", "EVENING", "NIGHT"]


class MonthPoint(BaseModel):
    month: str  # YYYY-MM
    minutes: int
    visits: int


class SlotCount(BaseModel):
    weekday: int  # 0 = 周一
    slot: Slot  # 下午 6–18（上午不单列）、晚上 18–24、深夜 0–6
    count: int


class PlayedTitle(BaseModel):
    title_id: uuid.UUID
    name: str
    times: int
    last_day: date


class MechanicCount(BaseModel):
    name: str
    count: int


class Companion(BaseModel):
    nickname: str
    avatar_url: str | None
    times: int  # 共同的桌位会话数


class CompanionRaw(BaseModel):
    user_id: uuid.UUID
    times: int


class PersonalStats(BaseModel):
    first: date | None  # 统计区间（营业日）；全部时为空
    last: date | None
    total_minutes: int
    visits: int
    visit_days: int
    first_visit: date | None
    playing_now: bool
    months: list[MonthPoint]
    top_slot: SlotCount | None
    slots: list[SlotCount]
    titles: list[PlayedTitle]
    mechanics: list[MechanicCount]
    avg_difficulty: float | None
    companions: list[Companion]


class ReportBrief(BaseModel):
    period: str
    kind: Literal["MONTH", "YEAR"]
    generated_at: datetime


class ReportOut(ReportBrief):
    stats: PersonalStats


# ---------- 数据质量、导出、备份（S9c） ----------

QualityKind = Literal[
    "LONG_SEAT", "OPEN_PAST_DAY", "EVENT_FAILED", "JOB_FAILING", "TRACK_SKEW", "BACKUP_STALE"
]
IssueStatus = Literal["OPEN", "RESOLVED", "IGNORED"]
ExportKind = Literal["seats", "orders", "placements", "events"]


class QualityDay(BaseModel):
    day: date
    seats: int
    bind_rate: float | None
    correction_rate: float | None
    open_seats: int  # 还没有计费截止的玩家
    table_sessions: int
    placement_coverage: float | None
    track_events: int
    skew_rate: float | None
    open_issues: int


class QualityDaily(BaseModel):
    start: date
    end: date
    days: list[QualityDay]


class QualityIssueOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    kind: QualityKind
    ref_type: str
    ref_id: str
    business_day: date | None
    detail: dict[str, Any]
    status: IssueStatus
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None
    ignore_reason: str | None


class IgnoreIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ScanOut(BaseModel):
    opened: int
    resolved: int


class BackupFile(BaseModel):
    name: str
    size: int
    modified_at: datetime


class BackupsOut(BaseModel):
    configured: bool
    files: list[BackupFile]
    stale_hours: int


# ---------- 运营报表（S13a，DAT-08） ----------


class TicketRow(BaseModel):
    type: str
    created: int
    done: int
    cancelled: int
    wait_minutes: float | None  # 平均等待（领取 − 创建）
    wait_n: int
    handle_minutes: float | None  # 平均处理（完成 − 领取）
    handle_n: int


class ExceptionRow(BaseModel):
    type: str
    opened: int
    resolved: int  # 自动关闭
    dismissed: int  # 手工关闭
    still_open: int


class Ratio(BaseModel):
    """比率：分母为 0 时 value 为空。"""

    numerator: int
    denominator: int
    value: float | None


class ReservationBlock(BaseModel):
    valid: int
    arrived: int
    no_show: int
    cancelled: int
    arrival_rate: Ratio


class PartyBlock(BaseModel):
    created: int
    formed: int
    arrived: int
    cancelled: int
    form_rate: Ratio
    arrival_rate: Ratio


class UnmetBlock(BaseModel):
    by_kind: dict[str, int]
    total: int
    visits: int  # 人次
    rate: Ratio


class RentalBlock(BaseModel):
    rented: int
    returned: int
    lost: int
    overdue_now: int


class OpsReport(BaseModel):
    start: date
    end: date
    tickets: list[TicketRow]
    exceptions: list[ExceptionRow]
    reservations: ReservationBlock
    parties: PartyBlock
    unmet: UnmetBlock
    rentals: RentalBlock


# ---------- 获客渠道与营销活动（S13a，DAT-03） ----------

ChannelCode = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,31}$")]
Name32 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Note200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class CampaignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name32
    starts_on: date
    ends_on: date | None = None
    note: Note200 | None = None

    @model_validator(mode="after")
    def _check(self) -> CampaignIn:
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("结束日期不能早于开始日期")
        return self


class CampaignUpdate(CampaignIn):
    version: int


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date | None
    note: str | None
    created_at: datetime
    version: int


class ChannelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ChannelCode
    name: Name32
    campaign_id: uuid.UUID | None = None


class ChannelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name32
    campaign_id: uuid.UUID | None = None
    active: bool
    version: int


class ChannelOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    campaign_id: uuid.UUID | None
    campaign_name: str | None
    active: bool
    url: str  # {public_base_url}/c/<code>，后台生成二维码
    created_at: datetime
    version: int


class ChannelRow(BaseModel):
    channel_id: uuid.UUID
    code: str
    name: str
    campaign_id: uuid.UUID | None
    active: bool
    opens: int
    new_users: int
    arrived: int  # 其中绑定过玩家的（不限区间）
    arrival_rate: Ratio


class ChannelReport(BaseModel):
    start: date
    end: date
    rows: list[ChannelRow]
    total_new_users: int  # 区间内所有新注册用户（含没有来源的）
    unattributed_new_users: int


# ---------- 外部数据（S13d，DAT-09） ----------

WeatherKind = Literal["SUNNY", "CLOUDY", "RAIN", "SNOW", "OTHER"]
SchoolKind = Literal["TERM", "EXAM", "VACATION"]
Temp = Annotated[int, Field(strict=True, ge=-50, le=60)]


class WeatherIn(BaseModel):
    kind: WeatherKind
    temp_high: Temp | None = None
    temp_low: Temp | None = None
    precipitation: bool = False

    @model_validator(mode="after")
    def _order(self) -> WeatherIn:
        if self.temp_high is not None and self.temp_low is not None:
            if self.temp_low > self.temp_high:
                raise ValueError("最低气温不能高于最高气温")
        return self


class WeatherOut(WeatherIn):
    day: date
    source: Literal["MANUAL", "IMPORT", "ADAPTER"]
    updated_at: datetime


class WeatherImportIn(BaseModel):
    csv: Annotated[str, StringConstraints(max_length=40_000)]


class WeatherImportResult(BaseModel):
    rows: int


class SchoolPeriodIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    kind: SchoolKind
    start_day: date
    end_day: date

    @model_validator(mode="after")
    def _order(self) -> SchoolPeriodIn:
        if self.end_day < self.start_day:
            raise ValueError("结束日不能早于开始日")
        if (self.end_day - self.start_day).days > 366:
            raise ValueError("一个时段最长 367 天")
        return self


class SchoolPeriodUpdate(SchoolPeriodIn):
    version: int


class SchoolPeriodOut(SchoolPeriodIn):
    id: uuid.UUID
    version: int


DayType = Literal["WORKDAY", "WEEKEND", "HOLIDAY"]


class ExternalDay(BaseModel):
    day: date
    open: bool  # 当天有营业时段
    day_type: DayType
    school_kind: SchoolKind | None
    school_name: str | None
    weather: WeatherOut | None
    visits: int
    revenue_fen: int


class FactorGroup(BaseModel):
    key: str  # 日子类型 / 校历类型 / 天气类型 / 降水；缺失为 "NONE"
    days: int
    avg_visits: float | None
    avg_revenue_fen: int | None


class ExternalReport(BaseModel):
    start: date
    end: date
    open_days: int
    weather_days: int  # 营业日里有天气的天数
    school_days: int  # 营业日里有校历的天数
    by_day_type: list[FactorGroup]
    by_school: list[FactorGroup]
    by_weather: list[FactorGroup]
    by_precipitation: list[FactorGroup]
    days: list[ExternalDay]


# ---------- 经营预测（S15，DAT-10） ----------

ForecastBasis = Literal["SAME_WEEKDAY", "SAME_TYPE", "TYPE_ONLY", "INSUFFICIENT"]


class ForecastDay(BaseModel):
    day: date
    open: bool
    day_type: DayType
    school_kind: SchoolKind | None
    weather_kind: str | None
    basis: ForecastBasis | None  # 不营业为空
    samples: int  # 所用档的历史天数
    visits: float | None  # 预测人次（一位小数）；数据不足为空
    revenue_fen: int | None
    weather_factor_visits: float | None  # 没做天气修正为空
    weather_factor_revenue: float | None


class Forecast(BaseModel):
    generated_at: datetime
    today: date
    weeks: int
    weather: bool
    history_days: int  # 回看窗口里的营业日数
    backtest_days: int
    mae_visits: float | None  # 回测不足 7 天为空
    mae_revenue_fen: int | None
    days: list[ForecastDay]


# ---------- 回本与采购建议（S17，DAT-12） ----------


class PaybackCopy(BaseModel):
    copy_id: uuid.UUID
    code: str
    status: str
    purchase_price_fen: int | None  # 空表示未知
    purchased_on: date | None
    purchase_channel: str | None
    plays: int
    table_fee_fen: int  # 分摊到的桌费
    rental_fen: int  # 租金、逾期费、赔偿
    income_fen: int
    payback: float | None  # 收入 ÷ 采购价；未知或为 0 时为空
    cost_per_play_fen: int | None
    last_played_at: datetime | None


class PaybackTitle(BaseModel):
    title_id: uuid.UUID
    name: str
    copies: int
    priced_copies: int  # 已知采购价的盒数
    cost_fen: int  # 已知采购价之和
    plays: int
    income_fen: int
    priced_income_fen: int  # 已知采购价那几盒的收入（回本进度的分子）
    payback: float | None
    cost_per_play_fen: int | None
    last_played_at: datetime | None
    items: list[PaybackCopy]


class PaybackReport(BaseModel):
    titles: list[PaybackTitle]
    total_cost_fen: int
    total_income_fen: int
    unattributed_fee_fen: int  # 桌上没有桌游时段的桌费（不归属任何桌游）
    unpriced_copies: int


class PurchaseAdviceSettings(BaseModel):
    window_days: int = Field(default=90, ge=7, le=730)
    hot_plays_per_copy: int = Field(default=8, ge=1, le=1000)
    hot_unmet: int = Field(default=2, ge=1, le=1000)
    buy_min_demand: int = Field(default=2, ge=1, le=1000)
    idle_days: int = Field(default=60, ge=7, le=730)
    unmet_weight: int = Field(default=2, ge=0, le=10)  # 补货排序里"未满足"的权重（S28d）


class RestockAdvice(BaseModel):
    title_id: uuid.UUID
    name: str
    copies: int
    plays: int  # 窗口内
    plays_per_copy: float
    unmet: int
    wishes: int
    score: float


class BuyAdvice(BaseModel):
    title_id: uuid.UUID
    name: str
    wishes: int
    unmet: int
    demand: int


class IdleAdvice(BaseModel):
    copy_id: uuid.UUID
    code: str
    title_id: uuid.UUID
    name: str
    purchase_price_fen: int | None
    since: date  # 采购日期，未填为登记日期
    last_played_at: datetime | None
    suggestion: str


class PurchaseAdvice(BaseModel):
    settings: PurchaseAdviceSettings
    window_first: date
    window_last: date
    restock: list[RestockAdvice]
    buy: list[BuyAdvice]
    idle: list[IdleAdvice]
