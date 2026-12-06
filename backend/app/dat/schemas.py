"""DAT 接口的请求和响应模型（S9a spec §3~§6）。比率为 0~1 的小数，分母为 0 时为 null。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.txn.service import DailyReport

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
