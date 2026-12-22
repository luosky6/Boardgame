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
