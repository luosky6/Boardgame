"""RUL 的请求、响应和配置。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.rul.layout import scene_error, spoken
from app.txn.service import PublicOvertime, PublicPriceRow

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Code = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,32}$")]


ROLES_MAX = 120  # 角色很多的桌游（《星杯传说》73 个）也要放得下
STEPS_MAX = 200  # 公共讲解加每个角色一个单元
DEFAULT_NAME = "桌游助手"
# 讲解正文的上限（S31）：按要读的字算，示意图、动画和行首标记不算；LESSON_RAW 是连标记一起的
OPENING_TEXT, LESSON_TEXT, LESSON_RAW = 200, 320, 2400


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
    has_lesson: bool  # 有可以自己分步学的讲解：至少一种人数和扩展可用（S24b、S31）
    has_sheet: bool  # 有已发布的计分表，可以算分（S35）


class RuleGames(BaseModel):
    enabled: bool
    assistant_name: str
    question_max_chars: int
    default_edition_id: uuid.UUID | None  # 这张桌上只有一款有资料的桌游时默认选它
    missing: list[str]  # 这张桌上还没有规则资料的桌游名
    games: list[RuleGame]


class LessonAt(BaseModel):
    """本桌情况（S31）。空的项由后端按这张桌的登记预填；人数和扩展都可以由玩家改。"""

    players: int | None = Field(default=None, ge=1, le=20)
    exts: list[Code] | None = Field(default=None, max_length=30)  # 规则库里扩展的 key
    role: Code | None = None  # 空 = 还没定
    unit_id: uuid.UUID | None = None  # 正在看的单元，只在提问时用


class RuleAskIn(BaseModel):
    edition_id: uuid.UUID
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    session_id: uuid.UUID | None = None
    lesson: LessonAt | None = None


class LessonLink(BaseModel):
    id: uuid.UUID
    title: str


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
    explain: LessonLink | None  # 可以"看这一步的讲解"（S31）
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


SectionOrigin = Literal["ORIGINAL", "TRANSCRIBED", "EDITED"]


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
    origin: SectionOrigin | None  # 来历：原文 / 照图转写 / 整理过（S31）；空 = 旧资料没标
    segments: list[RuleSegment]
    notes: list[RuleNote]


LessonPart = Literal["GOAL", "SETUP", "TURN", "ACTION", "END", "PITFALL", "ROLE", "DEMO"]
LessonStage = Literal["OPENING", "LATER", "ROLE"]


class LessonPathIn(LessonAt):
    seen: dict[uuid.UUID, Annotated[str, StringConstraints(max_length=16)]] = Field(
        default_factory=dict, max_length=STEPS_MAX
    )  # 看过的单元和当时的标识
    table_id: uuid.UUID | None = None  # 只对店员有效


class LookupIn(LessonAt):
    """规则速查（S53）：人数、扩展没给时按这张桌的登记。"""

    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    table_id: uuid.UUID | None = None  # 只对店员有效


class LookupUnit(BaseModel):
    id: uuid.UUID
    kind: LessonPart
    title: str
    role: str | None  # 这段属于哪个角色；取正文时要带上
    role_names: list[str]
    snippet: str  # 正文里提到这个词的一句


class LookupOut(BaseModel):
    lessons: bool  # 查过讲解；false = 人数没选，或这种人数没有讲解
    units: list[LookupUnit]
    notes: list[RuleNote]
    entries: list[RuleEntry]  # 只按标题查到的规则书条目
    more: bool  # 还有没列出来的


class LessonExt(BaseModel):
    key: str
    name: str
    on: bool


class LessonRole(BaseModel):
    code: str
    name: str
    trait: str
    level: int | None  # 上手难度 1~3


class LessonUnitRow(BaseModel):
    """目录里的一项，不含正文。"""

    id: uuid.UUID
    stage: LessonStage
    kind: LessonPart
    title: str
    trigger: str | None
    roles: list[str]
    has_example: bool
    available: bool  # false = 这部分请店员讲
    rev: str
    changed: bool  # 看过之后内容改了


class LessonPathOut(BaseModel):
    """本桌的讲解目录。ready=false 时只能请店员教学。"""

    ready: bool
    players: int | None  # 空 = 没有登记，要玩家选
    counts: list[int]  # 这样带扩展时支持的人数
    best_players: list[int]
    max_with_exts: int  # 带上扩展最多几人
    solo: bool  # 有单人路线
    exts: list[LessonExt]
    missing_exts: list[str]  # 桌上在用、讲解不包含的扩展
    roles: list[LessonRole]  # 空 = 没有角色差别
    units: list[LessonUnitRow]


ArtName = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[^\s{}\[\]()@｜]{1,12}$")
]


class RuleArtIn(BaseModel):
    """图片素材（S31 §4a）：data URL，PNG 或 WebP。"""

    name: ArtName
    data_url: Annotated[str, StringConstraints(max_length=170_000)]


class RuleArtOut(BaseModel):
    name: str
    src: str  # data URL


class LessonUnitOut(BaseModel):
    id: uuid.UUID
    stage: LessonStage
    kind: LessonPart
    title: str
    text: str
    example: str | None
    cites: list[str]  # 例如"规则书第 8 页"
    rev: str
    art: list[RuleArtOut]  # 这个单元用到的图片素材


class LessonEventIn(LessonPathIn):
    event: Literal["EXAMPLE", "STAFF"]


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
    published: int
    spent_micro_today: int
    reserved_micro_today: int
    days: list[RulDay]  # 最近 7 个营业日里有人提问的，新的在前


# ---------- 导入文件 ----------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


SourceKind = Literal["RULEBOOK", "GLOSSARY", "ERRATA", "FAQ", "REPLY"]
KbFormat = Literal["WHOLE"]  # 整本规则回答（S29）；旧的切小节格式已不支持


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
    origin: SectionOrigin | None = None  # 没标的要店长补上才能发布（S31）


class IncludeFile(_Strict):
    """这份规则包含的一个扩展。店里没有登记这个扩展时不写版本编号。"""

    key: Code
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    edition_code: Text | None = None
    # 带这个扩展时支持的人数，以规则书或包装为准；店里登记了这个扩展时以登记的为准
    min_players: int | None = Field(default=None, ge=1, le=20)
    max_players: int | None = Field(default=None, ge=1, le=20)

    @model_validator(mode="after")
    def _players(self) -> IncludeFile:
        if (self.min_players is None) != (self.max_players is None):
            raise ValueError("支持的人数要同时写最少和最多")
        if self.min_players and self.max_players and self.min_players > self.max_players:
            raise ValueError("最少人数不能大于最多人数")
        return self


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


class RoleFile(_Strict):
    """角色（派系）。level 是上手难度，1 最容易。"""

    code: Code
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    ext: Code | None = None  # 只属于哪个扩展
    trait: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    level: int | None = Field(default=None, ge=1, le=3)


class LessonWhen(_Strict):
    """什么时候适用；不填表示都适用。"""

    min_players: int | None = Field(default=None, ge=1, le=20)
    max_players: int | None = Field(default=None, ge=1, le=20)
    exts: list[Code] = Field(default_factory=list, max_length=30)  # 都要有
    not_exts: list[Code] = Field(default_factory=list, max_length=30)  # 有一个就不适用
    roles: list[Code] = Field(default_factory=list, max_length=30)  # 其中之一

    @model_validator(mode="after")
    def _possible(self) -> LessonWhen:
        if self.min_players and self.max_players and self.min_players > self.max_players:
            raise ValueError("最少人数不能大于最多人数")
        if set(self.exts) & set(self.not_exts):
            raise ValueError("同一个扩展不能既需要又不适用")
        return self


class LessonEdit(_Strict):
    """一个讲解单元（S31）。店长保存即确认。"""

    kind: LessonPart
    stage: LessonStage = "OPENING"
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    trigger: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None
    ) = None
    when: LessonWhen = Field(default_factory=LessonWhen)
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LESSON_RAW)
    ]
    example: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None
    refs: list[Code] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _stage(self) -> LessonEdit:
        if (self.stage == "LATER") != (self.trigger is not None):
            raise ValueError("用到再看的单元要写触发提示，其他的不写")
        if (self.stage == "ROLE") != bool(self.when.roles):
            raise ValueError("角色单元要选角色，其他的不选")
        most = OPENING_TEXT if self.stage == "OPENING" else LESSON_TEXT
        if not 0 < len(spoken(self.text)) <= most:
            raise ValueError(f"这个单元的正文要有文字，最多 {most} 字")
        if wrong := scene_error(self.text) or scene_error(self.example or ""):
            raise ValueError(wrong)
        return self


class LessonFile(LessonEdit):
    note: Annotated[str, StringConstraints(max_length=300)] | None = None


class QuizFile(_Strict):
    """一道"学完会不会"的题（S31）：按这种人数和扩展，只看开局前的单元就该答得出。"""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    expect: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    refs: list[Code] = Field(min_length=1, max_length=10)
    players: int = Field(ge=1, le=20)
    exts: list[Code] = Field(default_factory=list, max_length=30)


def check_lesson(steps: list[LessonEdit], roles: list[RoleFile], ext_keys: set[str]) -> None:
    """条件里的扩展和角色都要存在；不对时抛 ValueError。"""
    codes = [r.code for r in roles]
    if len(set(codes)) != len(codes):
        raise ValueError("角色编号有重复")
    if bad := sorted({r.ext for r in roles if r.ext} - ext_keys):
        raise ValueError(f"角色所属的扩展没有登记：{'、'.join(bad)}")
    for x in steps:
        if bad := sorted({*x.when.exts, *x.when.not_exts} - ext_keys):
            raise ValueError(f"「{x.title}」的扩展没有登记：{'、'.join(bad)}")
        if bad := sorted(set(x.when.roles) - set(codes)):
            raise ValueError(f"「{x.title}」的角色没有登记：{'、'.join(bad)}")


class KbFile(_Strict):
    edition_code: Text
    name: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    language: str
    rulebook_version: str
    format: KbFormat = "WHOLE"
    includes: list[IncludeFile] = Field(default_factory=list, max_length=30)
    sources: list[SourceFile] = Field(min_length=1)
    sections: list[SectionFile] = Field(min_length=1)
    patches: list[PatchFile] = Field(default_factory=list)
    synonyms: list[SynonymFile] = Field(default_factory=list)
    questions: list[QuestionFile] = Field(default_factory=list)
    roles: list[RoleFile] = Field(default_factory=list, max_length=ROLES_MAX)
    lesson: list[LessonFile] = Field(
        default_factory=list, max_length=STEPS_MAX
    )  # 导入后要店长逐个确认
    quiz: list[QuizFile] = Field(default_factory=list, max_length=20)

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
        if any(s.covers for s in self.sections):
            raise ValueError("整本规则的段落不能有合并版")
        for s in self.sections:
            if s.doc not in docs:
                raise ValueError(f"小节 {s.code} 的资料 {s.doc} 没有登记来源")
            if s.ext is not None and s.ext not in keys:
                raise ValueError(f"小节 {s.code} 的扩展 {s.ext} 没有登记")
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
                raise ValueError(f"讲解「{step.title}」的依据编号不可用：{sorted(missing)}")
        check_lesson([*self.lesson], self.roles, set(keys))
        for t in self.quiz:
            if bad := (set(t.refs) - usable) | (set(t.exts) - set(keys)):
                raise ValueError(f"学完测试「{t.question}」的编号不可用：{sorted(bad)}")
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


class TitleRules(BaseModel):
    """一款桌游有没有规则资料、能不能初次教学。公开：桌游详情据此点亮或标灰按钮。"""

    enabled: bool  # 助手没开启时不显示按钮
    assistant_name: str
    edition_id: uuid.UUID | None  # 空 = 没有规则资料
    has_lesson: bool
    can_ask: bool  # 本人现在能不能用（在桌顾客或店员）；不能时提示入桌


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
    best_players: list[int]
    skip_players: list[int]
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
    format: Literal["WHOLE", "CHUNK"]  # CHUNK 是以前的切小节格式，只能看
    tested: bool  # 测试结果对得上现在的内容、模型和提示词
    passed: bool
    created_at: datetime
    published_at: datetime | None
    lesson_waiting: int = 0  # 待确认的讲解单元数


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
    origin: SectionOrigin | None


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
    stage: LessonStage
    title: str
    trigger: str | None
    when: LessonWhen
    text: str
    example: str | None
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
    # 现在不能发布的原因：NOT_TESTED / BROKEN / REVIEW / NOT_PASSED / FIGURES / ORIGIN
    blockers: list[str]
    figures: list[KbFigureOut]
    roles: list[RoleFile]
    lesson: list[KbLessonOut]
    lesson_ready: bool  # 至少有一种人数和扩展能学（还要这份规则库已发布）


class SectionEdit(_Strict):
    # 整本规则的段落多数没有标题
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


class RolesEdit(_Strict):
    roles: list[RoleFile] = Field(max_length=ROLES_MAX)


class LessonOrder(_Strict):
    ids: list[uuid.UUID] = Field(max_length=STEPS_MAX)  # 全部单元，按新的顺序


class OriginsEdit(_Strict):
    codes: list[Code] = Field(min_length=1, max_length=2000)
    origin: SectionOrigin


class LessonPreview(BaseModel):
    ready: bool
    ids: list[uuid.UUID]  # 适用的单元，按显示顺序


class LessonCheckRow(BaseModel):
    """一种人数和扩展下的检查结果。issues 见 lesson_path.check。"""

    players: int
    exts: list[str]  # 扩展名
    units: int
    chars: int
    ready: bool
    issues: list[str]


class LessonStatRow(BaseModel):
    id: uuid.UUID
    seen: int
    example: int
    asked: int
    staff: int


class LessonCheckOut(BaseModel):
    rows: list[LessonCheckRow]
    roles_waiting: list[str]  # 没有可用讲解的角色名
    stats: list[LessonStatRow]  # 最近 30 天
    tests: list[LessonTestOut]


class LessonTestOut(BaseModel):
    """一道"学完会不会"的题。MISS 漏讲 / WRONG 讲错或讲不清。"""

    id: uuid.UUID
    question: str
    expect: str
    refs: list[str]
    answer: str | None
    grade: Literal["RIGHT", "WRONG", "MISS"] | None
    note: str | None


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
LessonCheckOut.model_rebuild()
