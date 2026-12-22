"""RUL 的请求、响应和配置。"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.txn.service import PublicOvertime, PublicPriceRow

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Code = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,32}$")]


DEFAULT_NAME = "桌游助手"


class RulSettings(BaseModel):
    """配置 rul.settings。默认值见 rules-assistant.md §6。

    模型单价在 plt.llm_price（S28d）；历史版本里带着的旧单价字段读取时忽略。
    """

    enabled: bool = False
    # 顾客和店员看到的名字，店长可改；默认名由前端翻译
    assistant_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)
    ] = DEFAULT_NAME
    per_user_10min: int = Field(default=20, ge=1, le=200)
    per_table_day: int = Field(default=100, ge=1, le=2000)
    question_max_chars: int = Field(default=200, ge=20, le=500)
    history_turns: int = Field(default=3, ge=0, le=5)
    retention_days: int = Field(default=90, ge=1, le=730)
    require_quote: bool = True  # 引文核对（plan §4.3）；T02 对比后决定是否保留


class RuleGame(BaseModel):
    edition_id: uuid.UUID
    title_id: uuid.UUID
    name: str
    cover_url: str | None
    rulebook_version: str
    at_table: bool  # 正在这张桌上
    starters: list[str]  # 开场显示的常问问题，易错点在前


class RuleGames(BaseModel):
    enabled: bool
    assistant_name: str
    question_max_chars: int
    default_edition_id: uuid.UUID | None  # 这张桌上只有一款有资料的桌游时默认选它
    missing: list[str]  # 这张桌上还没有规则资料的桌游名
    games: list[RuleGame]


class RuleAskIn(BaseModel):
    edition_id: uuid.UUID
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    session_id: uuid.UUID | None = None


ResultCode = Literal["ANSWERED", "NOT_IN_RULES", "UNCLEAR", "OFF_TOPIC", "TEACH", "ERROR"]


class RuleDetail(BaseModel):
    label: str
    text: str


FeedbackReason = Literal["MISMATCH", "OFF_POINT", "UNCLEAR"]


class RuleMessageOut(BaseModel):
    """只给出处；原文从 /messages/{id}/entries 取（rules-assistant §4 第 9 条）。"""

    id: uuid.UUID
    session_id: uuid.UUID
    question: str
    result: ResultCode | None  # 空 = 还在处理
    conclusion: str  # 只有 ANSWERED 时不为空
    answer: str
    details: list[RuleDetail]
    related: list[str]  # 可以接着问的常问问题
    cites: list[str]  # 例如"规则书第 8 页"
    inferred: bool  # 答案里有推算出的数字
    suggest_ticket: Literal["RULES", "TEACH"] | None  # 建议给出的叫店员按钮
    helpful: bool | None
    feedback_reason: FeedbackReason | None
    created_at: datetime


class RuleChatOut(BaseModel):
    id: uuid.UUID
    edition_id: uuid.UUID
    messages: list[RuleMessageOut]


class RuleFeedbackIn(BaseModel):
    helpful: bool
    reason: FeedbackReason | None = None  # 只在 helpful=false 时有意义

    @model_validator(mode="after")
    def _reason_only_when_wrong(self) -> RuleFeedbackIn:
        if self.helpful and self.reason:
            raise ValueError("回答有用时不需要原因")
        return self


class RuleSegment(BaseModel):
    text: str
    marked: bool  # 回答依据的句子


class RuleNote(BaseModel):
    kind: Literal["ERRATA", "FAQ", "PITFALL", "UNCLEAR"]
    basis: str
    text: str
    marked: bool


class RuleEntry(BaseModel):
    """一条规则条目：全文分段，依据的句子标出来；相关补丁附在一起，勘误在前。"""

    label: str
    title: str
    segments: list[RuleSegment]
    notes: list[RuleNote]


class RulStatus(BaseModel):
    """店长看的运行状态。"""

    llm: str
    vector_ready: bool  # false = 只用关键词检索
    published: int
    spent_micro_today: int
    reserved_micro_today: int


# ---------- 导入文件 ----------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceFile(_Strict):
    doc: Code
    name: Text  # 显示名，例如"规则书"
    origin: Text
    license_note: Text


class SectionFile(_Strict):
    code: Code
    doc: Code
    page: int = Field(ge=1)
    title: str = Field(max_length=128)
    text: Text
    covers: list[Code] = Field(default_factory=list)


class SupersedeFile(_Strict):
    section: Code
    text: Text


class PatchFile(_Strict):
    code: Code
    kind: Literal["ERRATA", "FAQ", "PITFALL", "UNCLEAR"]
    text: Text
    basis: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    source_level: Literal["A", "B"]
    status: Literal["AUTO", "STAFF", "UNCLEAR", "PENDING"]
    sections: list[Code] = Field(min_length=1)
    supersedes: list[SupersedeFile] = Field(default_factory=list)


class SynonymFile(_Strict):
    aliases: list[Text] = Field(min_length=1)
    term: Text


class QuestionFile(_Strict):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
    kind: Literal["PITFALL", "NORMAL"] = "NORMAL"
    refs: list[Code] = Field(min_length=1)


class KbFile(_Strict):
    edition_code: Text
    name: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    language: str
    rulebook_version: str
    sources: list[SourceFile] = Field(min_length=1)
    sections: list[SectionFile] = Field(min_length=1)
    patches: list[PatchFile] = Field(default_factory=list)
    synonyms: list[SynonymFile] = Field(default_factory=list)
    questions: list[QuestionFile] = Field(default_factory=list)

    @model_validator(mode="after")
    def _references(self) -> KbFile:
        docs = {s.doc for s in self.sources}
        by_code = {s.code: s for s in self.sections}
        codes = [s.code for s in self.sections] + [p.code for p in self.patches]
        if len(set(codes)) != len(codes):
            raise ValueError("小节和补丁卡的编号有重复")
        for s in self.sections:
            if s.doc not in docs:
                raise ValueError(f"小节 {s.code} 的资料 {s.doc} 没有登记来源")
            if missing := set(s.covers) - set(by_code):
                raise ValueError(f"小节 {s.code} 合并了不存在的小节：{sorted(missing)}")
        for p in self.patches:
            if missing := set(p.sections) - set(by_code):
                raise ValueError(f"补丁卡 {p.code} 挂靠了不存在的小节：{sorted(missing)}")
            for old in p.supersedes:
                if old.section not in by_code or old.text not in by_code[old.section].text:
                    raise ValueError(f"补丁卡 {p.code} 取代的原文在 {old.section} 里找不到")
        usable = set(by_code) | {p.code for p in self.patches if p.status != "PENDING"}
        for q in self.questions:
            if missing := set(q.refs) - usable:
                raise ValueError(f"常问问题「{q.text}」的答案编号不可用：{sorted(missing)}")
        return self


class EvalResult(BaseModel):
    """发布前测试的汇总，写进 rule_kb.eval_result。只有数量和题号。"""

    passed: bool
    engine: str
    counts: dict[str, Any]


# ---------- 基础查询（S26，RUL-08）----------

Topic = Literal["GAMES", "TABLES", "PRICES", "HOURS"]
Level = Literal["BEGINNER", "MEDIUM", "HARD"]
Condition = Literal["players", "minutes", "level"]
PriceField = Literal["HOURLY", "CAP", "START", "OVERTIME"]


class BasicSettings(BaseModel):
    """配置 rul.basic（rules-assistant.md §1a）。列表的顺序就是显示顺序。"""

    topics: list[Topic] = ["GAMES", "TABLES", "PRICES", "HOURS"]
    shortcuts: list[Topic] = Field(default=["GAMES", "TABLES", "PRICES"], max_length=3)
    price_fields: list[PriceField] = ["HOURLY", "CAP"]
    price_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    pick_count: int = Field(default=3, ge=1, le=5)
    on_shelf_only: bool = False
    beginner_max: int = Field(default=2, ge=1, le=5)
    per_user_minute: int = Field(default=10, ge=1, le=100)
    per_network_minute: int = Field(default=120, ge=10, le=5000)

    @model_validator(mode="after")
    def _lists(self) -> BasicSettings:
        for items in (self.topics, self.shortcuts, self.price_fields):
            if len(set(items)) != len(items):
                raise ValueError("选项不能重复")
        if not set(self.shortcuts) <= set(self.topics):
            raise ValueError("首页快捷项只能选已开启的查询")
        if "PRICES" in self.topics and "HOURLY" not in self.price_fields:
            raise ValueError("开启价格查询时必须显示单价")
        return self


class BasicHome(BaseModel):
    assistant_name: str
    topics: list[Topic]  # 为空且 can_ask=false 时不显示入口
    shortcuts: list[Topic]
    seated: bool
    can_ask: bool  # 现在能不能问规则


class BasicQueryIn(BaseModel):
    """topic 为空时从 text 识别；带 topic 时只用下面的条件，忽略 text。"""

    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    topic: Topic | None = None
    players: int | None = Field(default=None, ge=1, le=20)
    minutes: int | None = Field(default=None, ge=1, le=1440)
    level: Level | None = None
    browse: bool = False  # 选桌游时不限条件也列出
    offset: int = Field(default=0, ge=0, le=5000)  # 换一批
    visitor: Annotated[str, StringConstraints(max_length=64)] | None = None  # 没登录的本机编号

    @model_validator(mode="after")
    def _something(self) -> BasicQueryIn:
        if not self.text and self.topic is None:
            raise ValueError("请输入内容或选择一项查询")
        return self


class BasicGame(BaseModel):
    title_id: uuid.UUID
    name: str
    cover_url: str | None
    min_players: int
    max_players: int
    duration_min: int
    available_count: int


class RelaxOption(BaseModel):
    """去掉这个条件后有几款。"""

    drop: Condition
    count: int


class BasicGames(BaseModel):
    items: list[BasicGame]
    total: int
    next_offset: int  # 换一批用；0 = 从头
    players: int | None
    minutes: int | None
    level: Level | None
    relax: list[RelaxOption]


class TablesBySize(BaseModel):
    capacity: int
    free: int


class BasicTables(BaseModel):
    free: int
    total: int
    sizes: list[TablesBySize]


class BasicHours(BaseModel):
    open_today: bool
    opens_at: datetime | None
    closes_at: datetime | None
    open_now: bool


class BasicPrices(BaseModel):
    today: Literal["WORKDAY", "HOLIDAY"]
    rows: list[PublicPriceRow]
    start_minutes: int | None
    overtime: PublicOvertime | None
    note: str | None


class BasicOut(BaseModel):
    """GAME_FORM = 问条件；TITLE = 提到了某款桌游；RULES_LOCKED = 入桌后才能问；
    ASK_RULES = 交给规则问答；UNKNOWN = 听不懂。PRICES 的 prices 为空 = 店里还没有价格。"""

    kind: Literal[
        "GAME_FORM",
        "GAMES",
        "TABLES",
        "HOURS",
        "PRICES",
        "TITLE",
        "RULES_LOCKED",
        "ASK_RULES",
        "UNKNOWN",
    ]
    seated: bool = False
    games: BasicGames | None = None
    tables: BasicTables | None = None
    hours: BasicHours | None = None
    prices: BasicPrices | None = None
    title: BasicGame | None = None


# ---------- 规则来源（S27f）----------

SourceKind = Literal["RULEBOOK", "GLOSSARY", "ERRATA", "FAQ", "REPLY"]


def _line(limit: int) -> Any:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)


class RuleSourceIn(BaseModel):
    """等级由种类决定：官方回复是 B 级，其余是 A 级。授权说明必填（rules-assistant §2）。"""

    model_config = ConfigDict(extra="forbid")

    title_id: uuid.UUID
    kind: SourceKind
    name: Annotated[str, _line(120)]
    url: Annotated[str, _line(1000)]
    publisher: Annotated[str, _line(64)]
    language: Annotated[str, _line(32)]
    version: Annotated[str, _line(64)] | None = None
    license: Annotated[str, _line(300)]
    basis: Annotated[str, _line(300)]
    download: bool = False  # true = 把 PDF 存到服务器；false = 只登记链接


class RuleSourceOut(BaseModel):
    id: uuid.UUID
    title_id: uuid.UUID
    title: str
    kind: str
    level: str
    name: str
    url: str
    publisher: str
    language: str
    version: str | None
    license: str
    basis: str
    size: int | None  # 空 = 只登记了链接
    created_at: datetime
