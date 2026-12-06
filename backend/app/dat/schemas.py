"""DAT 接口的请求和响应模型（S9a spec §3~§6）。比率为 0~1 的小数，分母为 0 时为 null。"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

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
