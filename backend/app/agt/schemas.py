"""AGT 的请求、响应和配置。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.rul.service import BasicOut, RuleMessageOut

ToolName = Literal[
    "pick_games",
    "free_tables",
    "opening_hours",
    "prices",
    "rules_answer",
    "game_info",
    "my_play",
    "my_reservations",
    "my_points",
    "table_board",
    "game_whereabouts",
    "open_tickets",
    "to_reshelve",
    "propose_call_staff",
    "propose_wish",
    "propose_reserve",
    "propose_open_game",
    "propose_claim_ticket",
    "propose_reshelve",
    "analyze_overview",
    "analyze_ops",
    "analyze_channels",
    "analyze_forecast",
    "analyze_payback",
    "analyze_purchase",
    # S27d 工作台
    "read_config",
    "propose_config",
    "read_pricing",
    "propose_pricing_draft",
    "list_reservations",
    "list_exceptions",
    "audit_log",
    "propose_assign_ticket",
    "propose_complete_ticket",
    "propose_dismiss_exception",
    "open_page",
    "list_files",
    "start_job",
]
TOOL_NAMES: tuple[str, ...] = ToolName.__args__  # type: ignore[attr-defined]


class AgtSettings(BaseModel):
    """配置 agt.settings。默认值见 store-assistant.md §6（数值为占位）。

    费用单位是微元（1 元 = 1,000,000）；单价单位是微元 / 千 token
    （同 rul.settings，open-questions 167）。
    """

    # 已登录、没有入桌的顾客能否自由提问（★ 默认不能）；没登录的访客始终不能
    visitor_free_form: bool = False
    customer_daily_micro: int = Field(default=200_000, ge=0, le=1_000_000_000)
    staff_daily_micro: int = Field(default=2_000_000, ge=0, le=1_000_000_000)
    store_daily_micro: int = Field(default=10_000_000, ge=0, le=1_000_000_000)
    turn_steps: int = Field(default=6, ge=1, le=20)
    turn_seconds: int = Field(default=60, ge=10, le=80)  # Nginx 读超时 90 秒，留余量
    customer_turn_micro: int = Field(default=20_000, ge=0, le=100_000_000)
    staff_turn_micro: int = Field(default=100_000, ge=0, le=100_000_000)
    manager_turn_micro: int = Field(default=500_000, ge=0, le=100_000_000)
    history_turns: int = Field(default=3, ge=0, le=5)
    disabled_tools: list[ToolName] = Field(default_factory=list)
    # S27b 待确认卡片：有效分钟数、一轮最多几张（占位）
    card_minutes: int = Field(default=10, ge=1, le=60)
    turn_cards: int = Field(default=3, ge=1, le=10)
    # S27d 店长工作台（store-assistant §6，占位）
    wb_steps: int = Field(default=20, ge=1, le=50)
    wb_seconds: int = Field(default=300, ge=30, le=1800)
    wb_card_minutes: int = Field(default=30, ge=1, le=240)
    wb_turn_cards: int = Field(default=5, ge=1, le=20)
    wb_history_turns: int = Field(default=10, ge=0, le=30)
    wb_keep_days: int = Field(default=180, ge=1, le=3650)
    wb_file_mb: int = Field(default=50, ge=1, le=200)
    wb_job_minutes: int = Field(default=30, ge=1, le=240)
    wb_jobs_parallel: int = Field(default=2, ge=1, le=10)
    price_in: int = Field(default=2000, ge=0, le=1_000_000)
    price_cached: int = Field(default=40, ge=0, le=1_000_000)
    price_out: int = Field(default=8000, ge=0, le=1_000_000)


class TurnIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    # 正在问的桌游（规则问答用）；店员可以带桌号，规则助手据此列出那张桌上的桌游
    edition_id: uuid.UUID | None = None
    rule_session_id: uuid.UUID | None = None
    table_id: uuid.UUID | None = None
    visitor: Annotated[str, StringConstraints(max_length=64)] | None = None


class Card(BaseModel):
    """一张工具结果卡片。kind 决定 data 的结构；规则卡片和基础查询卡片分别放 rule、basic。"""

    kind: str
    basic: BasicOut | None = None
    rule: RuleMessageOut | None = None
    data: dict[str, Any] | None = None


class AgentOut(BaseModel):
    text: str
    cards: list[Card]
    stopped: str | None = None  # STEPS / TIME / BUDGET / ERROR


class TurnOut(BaseModel):
    """route：BASIC 基础查询；RULE 规则问答；AGENT 门店助手；
    LIST 听不懂又不能自由提问，列出能查的几类（basic.kind=UNKNOWN）；LIMIT 额度用完。"""

    route: Literal["BASIC", "RULE", "AGENT", "LIST", "LIMIT"]
    basic: BasicOut | None = None
    rule: RuleMessageOut | None = None
    agent: AgentOut | None = None
    limit: Literal["SUBJECT", "STORE", "TURN"] | None = None


class AgtHome(BaseModel):
    free_form: bool  # 能不能自由提问
    exhausted: bool  # 今天的额度是否已经用完（不给金额）


class CardDecision(BaseModel):
    """S27b：确认（或取消）之后交还客户端的内容。params 只有编号和枚举。"""

    card_id: uuid.UUID
    action: str
    params: dict[str, Any]
    status: str


class CardReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    code: Annotated[str, StringConstraints(max_length=64)] | None = None


class RunRow(BaseModel):
    started_at: datetime
    subject_kind: str
    route: str
    status: str
    stop_reason: str | None
    steps: int
    tools: list[str]
    denied: int
    cost_micro: int
    duration_ms: int | None
    # S27b：本轮出的卡片、其中已确认的、客户端报告执行成功的
    cards: int = 0
    confirmed: int = 0
    executed: int = 0


class CostRow(BaseModel):
    subject_kind: str
    settled_micro: int
    reserved_micro: int


class Runs(BaseModel):
    day: date
    costs: list[CostRow]
    rows: list[RunRow]


# ---------- S27d 店长工作台 ----------

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Window = Annotated[str, StringConstraints(min_length=8, max_length=36)]


class WbSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None


class WbSessionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    archived: bool | None = None


class WbSessionOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    last_used_at: datetime
    archived: bool
    pending_cards: int  # 未处理、未过期的卡片
    running_turn_id: uuid.UUID | None  # 正在跑的一轮


class WbHoldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window: Window
    force: bool = False


class WbHoldOut(BaseModel):
    mine: bool  # False：另一个窗口正在用，这里只读


class WbEntryOut(BaseModel):
    seq: int
    turn_id: uuid.UUID | None
    kind: str  # ASK / STEP / ANSWER / RESULT / CARD / LINK / JOB / NOTE
    data: dict[str, Any]
    created_at: datetime


class WbTurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    window: Window


class WbTurnOut(BaseModel):
    turn_id: uuid.UUID


class WbFileOut(BaseModel):
    id: uuid.UUID
    name: str
    mime: str
    size: int
    created_at: datetime
    expires_at: datetime


class WbJobOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID | None
    kind: str
    title: str
    status: str  # QUEUED / RUNNING / DONE / FAILED / CANCELLED
    progress: int
    step_text: str | None
    result: dict[str, Any] | None
    error: str | None
    attempts: int
    created_at: datetime
    finished_at: datetime | None
    seen: bool


class WbUsage(BaseModel):
    """费用（微元）：本人今天的合计、最近一轮。店长不设上限，只显示。"""

    today_micro: int
    last_turn_micro: int | None
