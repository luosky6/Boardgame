"""RUL 的请求、响应和配置。"""

import uuid
from datetime import date, datetime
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
    # S24c：一次建库或重新测试最多花多少（微元，占位 5 元）
    build_max_micro: int = Field(default=5_000_000, ge=100_000, le=100_000_000)
    # S29：有文字的页里，图片占整页百分之几才要店长核对（占位）。更小的多是图标，更大的多是整页底图
    picture_min_percent: int = Field(default=10, ge=1, le=99)
    picture_max_percent: int = Field(default=90, ge=2, le=100)

    @model_validator(mode="after")
    def _pictures(self) -> RulSettings:
        if self.picture_min_percent >= self.picture_max_percent:
            raise ValueError("图片面积的下限要小于上限")
        return self


class RuleGame(BaseModel):
    edition_id: uuid.UUID
    title_id: uuid.UUID
    name: str
    cover_url: str | None
    rulebook_version: str
    at_table: bool  # 正在这张桌上
    starters: list[str]  # 开场显示的常问问题，易错点在前
    has_lesson: bool  # 有可以自己分步学的讲稿（S24b）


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


ResultCode = Literal["ANSWERED", "NOT_IN_RULES", "UNCLEAR", "OFF_TOPIC", "TEACH", "UNSURE", "ERROR"]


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


PatchKind = Literal["ERRATA", "FAQ", "PITFALL", "UNCLEAR", "HOUSE"]


class RuleNote(BaseModel):
    kind: PatchKind
    basis: str
    text: str
    marked: bool


class RuleEntry(BaseModel):
    """一条规则条目：全文分段，依据的句子标出来；相关补丁附在一起，勘误在前。"""

    label: str
    title: str
    original: Literal["EN", "OTHER"] | None  # 原文是外文时标明；空 = 中文（S29）
    segments: list[RuleSegment]
    notes: list[RuleNote]


LessonPart = Literal["GOAL", "SETUP", "TURN", "ACTION", "END", "PITFALL"]


class LessonOut(BaseModel):
    """讲稿的一段（S24b）。rev 随讲稿内容变化，取下一段时带回来。"""

    rev: str
    restarted: bool  # 讲稿已更新，从第 1 段重新开始
    step: int
    total: int
    kind: LessonPart
    title: str
    text: str
    cites: list[str]  # 例如"规则书第 8 页"


class RulDay(BaseModel):
    """一个营业日的规则问答统计，不含任何问题和回答（S29）。"""

    day: date
    asked: int
    reused: int  # 直接用了之前相同问题的回答
    reviewed: int  # 做过二次核对，含没核对成的
    differed: int  # 两次核对不一致
    review_failed: int
    failed: int
    tokens_in: int
    tokens_cached: int
    cost_micro: int


class RulStatus(BaseModel):
    """店长看的运行状态。"""

    llm: str
    vector_ready: bool  # false = 只用关键词检索
    published: int
    spent_micro_today: int
    reserved_micro_today: int
    days: list[RulDay]  # 最近 7 个营业日里有人提问的，新的在前


# ---------- 导入文件 ----------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


SourceKind = Literal["RULEBOOK", "GLOSSARY", "ERRATA", "FAQ", "REPLY"]
KbFormat = Literal["CHUNK", "WHOLE"]  # 检索小节后回答 / 整本规则回答（S29）


class SourceFile(_Strict):
    doc: Code
    name: Text  # 显示名，例如"规则书"
    origin: Text
    license_note: Text
    kind: SourceKind = "RULEBOOK"  # 决定在规则包里的先后和冲突时听谁的（S29）
    version: str | None = None


class SectionFile(_Strict):
    code: Code
    doc: Code
    page: int = Field(ge=1)
    title: str = Field(max_length=128)
    text: Text
    covers: list[Code] = Field(default_factory=list)
    ext: Code | None = None  # 只属于哪个扩展


class IncludeFile(_Strict):
    """这份规则包含的一个扩展。店里没有登记这个扩展时不写版本编号。"""

    key: Code
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    edition_code: Text | None = None


class SupersedeFile(_Strict):
    section: Code
    text: Text


class PatchFile(_Strict):
    code: Code
    kind: PatchKind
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


class LessonFile(_Strict):
    kind: LessonPart
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    refs: list[Code] = Field(min_length=1, max_length=10)
    note: Annotated[str, StringConstraints(max_length=300)] | None = None


class KbFile(_Strict):
    edition_code: Text
    name: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    language: str
    rulebook_version: str
    format: KbFormat = "CHUNK"
    includes: list[IncludeFile] = Field(default_factory=list, max_length=30)
    sources: list[SourceFile] = Field(min_length=1)
    sections: list[SectionFile] = Field(min_length=1)
    patches: list[PatchFile] = Field(default_factory=list)
    synonyms: list[SynonymFile] = Field(default_factory=list)
    questions: list[QuestionFile] = Field(default_factory=list)
    lesson: list[LessonFile] = Field(default_factory=list, max_length=15)  # 导入后要店长逐段确认

    @model_validator(mode="after")
    def _references(self) -> KbFile:
        docs = {s.doc for s in self.sources}
        by_code = {s.code: s for s in self.sections}
        codes = [s.code for s in self.sections] + [p.code for p in self.patches]
        if len(set(codes)) != len(codes):
            raise ValueError("小节和补丁卡的编号有重复")
        keys = [x.key for x in self.includes]
        editions = [x.edition_code for x in self.includes if x.edition_code]
        if len(set(keys)) != len(keys) or len(set(editions)) != len(editions):
            raise ValueError("包含的扩展有重复")
        if self.format == "WHOLE":
            if any(s.covers for s in self.sections):
                raise ValueError("整本规则的段落不能有合并版")
        elif keys or any(p.kind == "HOUSE" for p in self.patches):
            raise ValueError("只有整本规则格式可以包含扩展和本店的约定")
        for s in self.sections:
            if s.doc not in docs:
                raise ValueError(f"小节 {s.code} 的资料 {s.doc} 没有登记来源")
            if s.ext is not None and s.ext not in keys:
                raise ValueError(f"小节 {s.code} 的扩展 {s.ext} 没有登记")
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
        for step in self.lesson:
            if missing := set(step.refs) - usable:
                raise ValueError(f"讲稿「{step.title}」的依据编号不可用：{sorted(missing)}")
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


class RuleUploadIn(BaseModel):
    """店长在工作台上传的规则书 PDF（S24c）。"""

    model_config = ConfigDict(extra="forbid")

    title_id: uuid.UUID
    kind: SourceKind
    name: Annotated[str, _line(120)]
    publisher: Annotated[str, _line(64)]
    language: Annotated[str, _line(32)]
    version: Annotated[str, _line(64)] | None = None
    license: Annotated[str, _line(300)]


class RuleSourceOut(BaseModel):
    id: uuid.UUID
    title_id: uuid.UUID
    title: str
    kind: str
    level: str
    name: str
    url: str | None  # 店长上传的没有网址
    publisher: str
    language: str
    version: str | None
    license: str
    basis: str
    size: int | None  # 空 = 只登记了链接
    created_at: datetime


# ---------- 规则库维护（S24c）----------

TestKind = Literal["PITFALL", "NORMAL", "NONE"]
Grade = Literal["RIGHT", "WRONG", "MISS"]


class KbRow(BaseModel):
    id: uuid.UUID
    title_id: uuid.UUID
    edition_id: uuid.UUID
    name: str
    language: str
    rulebook_version: str
    version_no: int
    status: Literal["DRAFT", "PUBLISHED", "RETIRED"]
    format: KbFormat
    tested: bool  # 测试结果对得上现在的内容、模型和提示词
    passed: bool
    created_at: datetime
    published_at: datetime | None


class BuildExpansion(_Strict):
    """这份资料属于哪个扩展：店里登记过的给版本，没有登记的写名称。"""

    edition_id: uuid.UUID | None = None
    name: Annotated[str, _line(64)] | None = None

    @model_validator(mode="after")
    def _one(self) -> BuildExpansion:
        if (self.edition_id is None) == (self.name is None):
            raise ValueError("扩展的版本和名称要填且只填一个")
        return self


class BookDiff(BaseModel):
    topic: str
    zh: str
    other: str
    zh_at: str  # 出处；空 = 没有写到
    other_at: str


class BookChoice(BaseModel):
    """同时选了中文和外文规则书：列出差别，等店长选用哪一份（S29）。"""

    zh: list[str]  # 资料名称
    other: list[str]
    diffs: list[BookDiff]
    book: Literal["ZH", "OTHER"] | None  # 已经选了哪一份


class KbSourceOut(BaseModel):
    doc: str
    name: str
    origin: str
    license_note: str
    kind: SourceKind = "RULEBOOK"
    version: str | None = None


class KbSectionOut(BaseModel):
    code: str
    doc: str
    page: int
    title: str
    text: str
    covers: list[str]
    ext: str | None  # 只属于哪个扩展


class KbIncludeOut(BaseModel):
    key: str
    name: str
    edition_id: uuid.UUID | None  # 空 = 店里没有登记这个扩展


class KbPatchOut(BaseModel):
    code: str
    kind: PatchKind
    text: str
    basis: str
    source_level: str
    status: Literal["AUTO", "STAFF", "UNCLEAR", "PENDING"]
    sections: list[str]
    supersedes: list[str]  # 被取代的原文


class KbAnswerOut(BaseModel):
    reason: str
    conclusion: str
    answer: str
    details: list[RuleDetail]
    cites: list[str]


class KbTestOut(BaseModel):
    id: uuid.UUID
    position: int
    kind: TestKind
    question: str
    expect: str
    refs: list[str]
    answers: list[KbAnswerOut]
    model_grade: str | None  # RIGHT / WRONG / MISS / BROKEN
    model_note: str | None
    staff_grade: str | None
    must_review: bool  # 发布前店长必须看过
    reviewed: bool


class KbLessonOut(BaseModel):
    id: uuid.UUID
    kind: LessonPart
    title: str
    text: str
    refs: list[str]
    note: str | None  # NUMBER / CHANGED / 独立核对写的原因
    confirmed: bool


class KbFigureOut(BaseModel):
    """没有可靠读出的插图或表格；截图另取。"""

    id: uuid.UUID
    doc: str
    page: int
    is_table: bool
    text: str
    status: Literal["ADDED", "DONE"] | None


class KbDetail(KbRow):
    includes: list[KbIncludeOut]
    sources: list[KbSourceOut]
    sections: list[KbSectionOut]
    patches: list[KbPatchOut]
    synonyms: list[SynonymFile]
    questions: list[QuestionFile]
    tests: list[KbTestOut]
    counts: dict[str, Any]
    to_review: int
    blockers: list[str]  # 现在不能发布的原因：NOT_TESTED / BROKEN / REVIEW / NOT_PASSED / FIGURES
    figures: list[KbFigureOut]
    lesson: list[KbLessonOut]
    lesson_ready: bool  # 顾客现在能不能用（还要这份规则库已发布）
    lesson_missing: list[LessonPart]  # 必需但还没有的种类


class SectionEdit(_Strict):
    # 整本规则的段落多数没有标题；旧格式的小节必须有
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class PatchEdit(_Strict):
    """保存即店员确认。"""

    kind: PatchKind
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    basis: Annotated[str, _line(128)]
    sections: list[Code] = Field(min_length=1, max_length=5)


class FigureEdit(_Strict):
    """title、text 都给时补录成新小节；都不给表示核对过，不用补录。"""

    title: Annotated[str, _line(128)] | None = None
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)
    ] | (None) = None

    @model_validator(mode="after")
    def _both(self) -> FigureEdit:
        if (self.title is None) != (self.text is None):
            raise ValueError("标题和内容要一起填")
        return self


class LessonEdit(_Strict):
    """保存即店长确认。"""

    kind: LessonPart
    title: Annotated[str, _line(30)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    refs: list[Code] = Field(min_length=1, max_length=10)


class SynonymsEdit(_Strict):
    synonyms: Annotated[list[SynonymEdit], Field(max_length=200)]


class SynonymEdit(_Strict):
    aliases: list[Annotated[str, _line(20)]] = Field(min_length=1, max_length=10)
    term: Annotated[str, _line(64)]


class QuestionsEdit(_Strict):
    questions: list[QuestionFile] = Field(max_length=50)


class TestIn(_Strict):
    kind: TestKind
    question: Annotated[str, _line(200)]
    expect: Annotated[str, _line(500)]
    refs: list[Code] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def _refs(self) -> TestIn:
        if self.kind != "NONE" and not self.refs:
            raise ValueError("要写明答案所在的编号")
        return self


class TestReview(_Strict):
    grade: Grade | None = None  # 空 = 同意模型的判定


class FeedbackRow(BaseModel):
    """一条"答得不对"。不含提问人。"""

    id: uuid.UUID
    kb_id: uuid.UUID  # 加入测试题时，依据的编号从这份里选（草稿，没有草稿时是线上版）
    title_id: uuid.UUID
    game: str
    version_no: int
    question: str
    result: str | None
    conclusion: str
    answer: str
    details: list[RuleDetail]
    cites: list[str]
    reason: FeedbackReason | None
    created_at: datetime


class FeedbackHandle(_Strict):
    """test 为空 = 没有问题；否则加进草稿的测试题。"""

    test: TestIn | None = None


class FeedbackHandled(BaseModel):
    kb_id: uuid.UUID | None  # 加进了哪份草稿


SynonymsEdit.model_rebuild()
