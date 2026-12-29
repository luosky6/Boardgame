"""RUL 规则助手的表（schema: rul）。规则见 docs/domain/rules-assistant.md。

规则原文、问题和回答都只存在这里，不进日志和事件。费用用整数微元（1 元 = 1,000,000 微元），
是模型调用成本，不属于资金流水。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    REAL,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    text as sql,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "rul"

DRAFT, PUBLISHED, RETIRED = "DRAFT", "PUBLISHED", "RETIRED"
PENDING, DONE, FAILED = "PENDING", "DONE", "FAILED"

ANSWERED = "ANSWERED"
NOT_IN_RULES = "NOT_IN_RULES"
UNCLEAR = "UNCLEAR"
OFF_TOPIC = "OFF_TOPIC"
TEACH = "TEACH"
ERROR = "ERROR"
UNSURE = "UNSURE"  # 两次核对不一致，不给结论（S29）

CHUNK, WHOLE = "CHUNK", "WHOLE"

PITFALL = "PITFALL"
HOUSE = "HOUSE"  # 本店的约定，只用于新格式（S29）


class RuleKb(Base):
    """规则知识库：某个桌游版本的一份发布版。同一版本最多一份 PUBLISHED。"""

    __tablename__ = "rule_kb"
    __table_args__ = (
        UniqueConstraint("store_id", "edition_id", "version_no"),
        Index(
            "uq_rule_kb_published",
            "store_id",
            "edition_id",
            unique=True,
            postgresql_where=sql("status = 'PUBLISHED'"),
        ),
        CheckConstraint("format IN ('CHUNK', 'WHOLE')", name="format"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    edition_id: Mapped[uuid.UUID]  # GAM 的版本，不建外键
    title_id: Mapped[uuid.UUID]  # GAM 的作品，用于从桌游详情进入和显示封面
    name: Mapped[str] = mapped_column(String(64))  # 对话框里显示的桌游名
    language: Mapped[str] = mapped_column(String(16))
    rulebook_version: Mapped[str] = mapped_column(String(32))
    version_no: Mapped[int]
    status: Mapped[str] = mapped_column(String(12))
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)  # 名称、出处、授权说明
    embed_model: Mapped[str | None] = mapped_column(String(64))  # 空 = 没有向量，只用关键词
    eval_result: Mapped[dict[str, Any] | None]  # 最近一次发布前测试的汇总（不含原文）
    created_at: Mapped[datetime]
    published_at: Mapped[datetime | None]
    # 草稿每改一次加 1；测试结果只对 tested_revision 那一版有效（S24c）
    revision: Mapped[int] = mapped_column(Integer, server_default=sql("0"), default=0)
    tested_revision: Mapped[int | None]
    # CHUNK 检索小节后回答 / WHOLE 读完整的规则包回答（S29），决定走哪套流程
    format: Mapped[str] = mapped_column(String(8), server_default=sql("'CHUNK'"), default=CHUNK)
    # 还包含哪些扩展（S29）：[{"key", "name", "edition_id"}]；店里没登记的 edition_id 为空
    includes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=sql("'[]'"), default=list
    )
    # 角色（派系）名单（S31）：[{"code", "name", "ext"（扩展的 key，可空）, "trait", "level"}]
    roles: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=sql("'[]'"), default=list
    )


class RuleSection(Base):
    """规则小节：原文按标题切出的一段。covers 不为空表示它是成组步骤的合并版。"""

    __tablename__ = "rule_section"
    __table_args__ = (
        UniqueConstraint("kb_id", "code"),
        CheckConstraint("origin IN ('ORIGINAL', 'TRANSCRIBED', 'EDITED')", name="origin"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    code: Mapped[str] = mapped_column(String(32))
    doc: Mapped[str] = mapped_column(String(32))
    page: Mapped[int]
    title: Mapped[str] = mapped_column(String(128))
    text: Mapped[str] = mapped_column(Text)
    covers: Mapped[list[str]] = mapped_column(JSONB, server_default=sql("'[]'"))
    ext: Mapped[str | None] = mapped_column(String(32))  # 只属于哪个扩展（includes 的 key）
    # 来历（S31），字典 rul.section_origin；只用于显示，不交给模型。空 = 没标，不能发布
    origin: Mapped[str | None] = mapped_column(String(12))


class RulePatch(Base):
    """补丁卡：勘误、FAQ、易错点、没写清楚。优先于原文。"""

    __tablename__ = "rule_patch"
    __table_args__ = (UniqueConstraint("kb_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(12))  # 字典 rul.patch_kind
    text: Mapped[str] = mapped_column(Text)
    basis: Mapped[str] = mapped_column(String(128))  # 依据，显示给用户
    source_level: Mapped[str] = mapped_column(String(1))  # A / B
    status: Mapped[str] = mapped_column(String(12))  # AUTO / STAFF / UNCLEAR / PENDING
    sections: Mapped[list[str]] = mapped_column(JSONB)  # 挂靠的小节编号
    # 被取代的原文：[{"section": 编号, "text": 原句}]
    supersedes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=sql("'[]'"))


class RuleSource(Base):
    """店长在工作台确认过的规则来源（S27f）：只登记链接，或同时把 PDF 存到服务器。

    文件在 AGT_FILE_DIR/<门店>/rules/<编号>；没有下载的 size、sha256 为空。
    店长上传的没有网址（S24c）。要建库、发布后才用于规则问答。
    """

    __tablename__ = "rule_source"
    __table_args__ = (
        UniqueConstraint("store_id", "title_id", "url"),
        CheckConstraint("(size IS NULL) = (sha256 IS NULL)", name="file"),
        CheckConstraint("(kind = 'REPLY') = (level = 'B') AND level IN ('A', 'B')", name="level"),
        CheckConstraint("url IS NOT NULL OR sha256 IS NOT NULL", name="origin"),
        Index(
            "uq_rule_source_upload",
            "store_id",
            "title_id",
            "sha256",
            unique=True,
            postgresql_where=sql("url IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID]  # GAM 的作品，不建外键
    kind: Mapped[str] = mapped_column(String(12))  # 字典 rul.source_kind
    level: Mapped[str] = mapped_column(String(1))  # A / B，由 kind 决定
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(1000))
    publisher: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(32))
    version: Mapped[str | None] = mapped_column(String(64))
    license: Mapped[str] = mapped_column(String(300))  # 授权说明，店长确认过
    basis: Mapped[str] = mapped_column(String(300))  # 为什么算官方来源
    size: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime]


class RuleChunk(Base):
    """检索片段：小节或补丁卡切成的短段和它的向量。"""

    __tablename__ = "rule_chunk"
    __table_args__ = (Index("ix_rule_chunk_kb", "kb_id"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    ref_code: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    vec: Mapped[list[float]] = mapped_column(ARRAY(REAL))


class RuleSynonym(Base):
    """顾客叫法 → 规则术语。"""

    __tablename__ = "rule_synonym"
    __table_args__ = (Index("ix_rule_synonym_kb", "kb_id"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    aliases: Mapped[list[str]] = mapped_column(JSONB)
    term: Mapped[str] = mapped_column(String(64))


class RuleQuestion(Base):
    """常问问题：开场和回答后显示。只存问题和答案所在编号，不存答案。"""

    __tablename__ = "rule_question"
    __table_args__ = (UniqueConstraint("kb_id", "position"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    position: Mapped[int]
    text: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(12))  # PITFALL / NORMAL
    refs: Mapped[list[str]] = mapped_column(JSONB)  # 小节或补丁卡编号


class QaSession(Base):
    """一次对话：一个人问一款桌游。"""

    __tablename__ = "qa_session"
    __table_args__ = (Index("ix_qa_session_user", "user_id"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    edition_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    created_at: Mapped[datetime]


class QaMessage(Base):
    """一问一答。question 存的是去掉手机号等之后的文字。"""

    __tablename__ = "qa_message"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),
        Index("ix_qa_message_session", "session_id", "created_at"),
        Index("ix_qa_message_reuse", "kb_id", "question_hash"),
        Index("ix_qa_message_created", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.qa_session.id"))
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    user_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID | None]  # 店员提问为空，不占桌位次数
    business_day: Mapped[date]
    idempotency_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(8))
    question: Mapped[str] = mapped_column(Text)
    question_hash: Mapped[str] = mapped_column(String(64))
    engine: Mapped[str] = mapped_column(String(64))  # 模型 + 提示词版本
    follow_up: Mapped[bool] = mapped_column(Boolean)  # 带了历史对话，不参与复用
    result: Mapped[str | None] = mapped_column(String(16))
    conclusion: Mapped[str | None] = mapped_column(String(64))
    answer: Mapped[str | None] = mapped_column(Text)
    # [{"label", "text"}]
    details: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=sql("'[]'"))
    related: Mapped[list[str]] = mapped_column(JSONB, server_default=sql("'[]'"))
    # [{"code", "label", "quotes"}]；引文只用来在规则条目里标亮
    cites: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=sql("'[]'"))
    inferred: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    fallback: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    reused: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    helpful: Mapped[bool | None]
    feedback_reason: Mapped[str | None] = mapped_column(String(16))
    reserved_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))
    cost_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # S29：二次核对的结果，空 = 不需要核对；SAME 一致 / DIFF 不一致 / FAILED 没核对成
    review: Mapped[str | None] = mapped_column(String(8))
    # S29：提问时桌上在用的扩展（版本编号，已排序）；不同时不复用回答
    exts: Mapped[list[str]] = mapped_column(JSONB, server_default=sql("'[]'"), default=list)
    # S29：输入用量，用来算缓存命中率
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_cached: Mapped[int | None] = mapped_column(Integer)
    # S31：提问时正在看的讲解单元；带单元的提问不和别人互相复用，常问问题除外（S34）
    unit_id: Mapped[uuid.UUID | None]
    # S31：回答依据对得上的讲解单元 {"id", "title"}，由程序匹配
    explain: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    # "答得不对"的处理（S24c）：TEST 加入测试题 / DISMISSED 没有问题
    handled: Mapped[str | None] = mapped_column(String(12))
    handled_at: Mapped[datetime | None]


class RulePage(Base):
    """规则来源每一页读出的文字，重新建库时不用再读、再识别。"""

    __tablename__ = "rule_page"
    __table_args__ = ({"schema": SCHEMA},)

    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.rule_source.id", ondelete="CASCADE"), primary_key=True
    )
    page: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    ocr: Mapped[bool] = mapped_column(Boolean)  # 图片识别出来的，可能有错字
    cut: Mapped[bool] = mapped_column(Boolean)  # 识别结果太长被截断
    # 插图和表格的位置、单独识别出的文字，见 adapters/ocr.py
    regions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=sql("'[]'"))


class RuleBuild(Base):
    """一次建库 BUILD、重新测试 TEST、起草讲解 LESSON 或学完测试 QUIZ。由 AGT 的后台任务执行。"""

    __tablename__ = "rule_build"
    __table_args__ = (
        CheckConstraint("kind IN ('BUILD', 'TEST', 'LESSON', 'QUIZ')", name="kind"),
        CheckConstraint("book IN ('ZH', 'OTHER')", name="book"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(8))
    title_id: Mapped[uuid.UUID]
    edition_id: Mapped[uuid.UUID]
    source_ids: Mapped[list[str]] = mapped_column(JSONB)
    # S29：哪些资料属于扩展：[{"key", "name", "edition_code"（可空）, "source_ids"}]
    exts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=sql("'[]'"), default=list
    )
    # S29：同时有中文和外文规则书时的差别（compose.Comparison）；店长选定 book 才继续
    comparison: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    book: Mapped[str | None] = mapped_column(String(8))  # ZH / OTHER
    kb_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.rule_kb.id", ondelete="SET NULL")
    )
    cost_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"), default=0)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # 只有数量
    # S31：起草讲解时已经写入的单元数；重试时不再写，免得盖掉店长改过的
    lesson_written: Mapped[int | None]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class RuleBuildCall(Base):
    """建库时的每次模型调用。重试时直接用已有的回复，不重复付费；建完就删。

    reply 为空 = 还没有结果：进程中断过的，重试前先按预留值结算。
    """

    __tablename__ = "rule_build_call"
    __table_args__ = ({"schema": SCHEMA},)

    build_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.rule_build.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    ref_id: Mapped[uuid.UUID]  # 费用账本里的编号
    reserved_micro: Mapped[int] = mapped_column(BigInteger)
    reply: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class RuleTest(Base):
    """发布前测试题和最近一次结果。"""

    __tablename__ = "rule_test"
    __table_args__ = (
        UniqueConstraint("kb_id", "position"),
        CheckConstraint("kind IN ('PITFALL', 'NORMAL', 'NONE')", name="kind"),
        CheckConstraint("staff_grade IS NULL OR reviewed_at IS NOT NULL", name="review"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id", ondelete="CASCADE"))
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))
    question: Mapped[str] = mapped_column(String(200))
    expect: Mapped[str] = mapped_column(Text)  # 标准答案
    refs: Mapped[list[str]] = mapped_column(JSONB)
    # [{"reason", "conclusion", "answer", "details", "cites"}]，每次提问一条
    answers: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=sql("'[]'"), default=list
    )
    model_grade: Mapped[str | None] = mapped_column(String(8))  # RIGHT / WRONG / MISS / BROKEN
    model_note: Mapped[str | None] = mapped_column(String(300))
    staff_grade: Mapped[str | None] = mapped_column(String(8))
    reviewed_at: Mapped[datetime | None]


class RuleLessonStep(Base):
    """讲解单元（S24b、S31）：只讲一件事，附条件和出现时机。取用时不调用模型。

    哪些单元适合哪一桌、什么时候能用，见 service/lesson_path.py。
    """

    __tablename__ = "rule_lesson_step"
    __table_args__ = (
        UniqueConstraint("kb_id", "position"),
        CheckConstraint(
            "kind IN ('GOAL', 'SETUP', 'TURN', 'ACTION', 'END', 'PITFALL', 'ROLE', 'DEMO')",
            name="kind",
        ),
        CheckConstraint("stage IN ('OPENING', 'LATER', 'ROLE')", name="stage"),
        CheckConstraint("(stage = 'LATER') = (trigger IS NOT NULL)", name="trigger"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id", ondelete="CASCADE"))
    position: Mapped[int]  # 显示的顺序，由店长调整
    kind: Mapped[str] = mapped_column(String(8))  # 字典 rul.lesson_part
    # 字典 rul.lesson_stage
    stage: Mapped[str] = mapped_column(String(8), server_default="OPENING", default="OPENING")
    trigger: Mapped[str | None] = mapped_column(String(40))  # "用到再看"：看见什么情况时看
    # 条件（schemas.LessonWhen），缺的键表示不限
    when: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql("'{}'"), default=dict)
    title: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text)
    example: Mapped[str | None] = mapped_column(Text)
    refs: Mapped[list[str]] = mapped_column(JSONB)  # 小节或补丁卡编号
    # 要店长留意的：NUMBER 数字对不上 / CHANGED 依据改过 / TEST 学完测试答错 / 其他为核对写的原因
    note: Mapped[str | None] = mapped_column(String(300))
    confirmed_at: Mapped[datetime | None]


class RuleArt(Base):
    """讲解用的图片素材（S31 §4a）：从说明书抠出的图标、牌面、配件。

    按桌游版本存，规则库发新版不用重传。
    """

    __tablename__ = "rule_art"
    __table_args__ = (
        UniqueConstraint("store_id", "edition_id", "name"),
        CheckConstraint("mime IN ('image/png', 'image/webp')", name="mime"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    edition_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(12))
    mime: Mapped[str] = mapped_column(String(32))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime]


class ScoreSheet(Base):
    """计分表（S35）：某个桌游版本怎么算总分和名次，内容见 app/rul/score.py 的 Sheet。

    PUBLISHED 在用 / REVIEW 引用的规则改了，等店长复核 / DISABLED 店长停用 /
    RETIRED 被新版取代（填到一半的还能算完）。
    """

    __tablename__ = "score_sheet"
    __table_args__ = (
        UniqueConstraint("store_id", "edition_id", "version_no"),
        Index(
            "uq_score_sheet_published",
            "store_id",
            "edition_id",
            unique=True,
            postgresql_where=sql("status = 'PUBLISHED'"),
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'PUBLISHED', 'REVIEW', 'DISABLED', 'RETIRED')", name="status"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    edition_id: Mapped[uuid.UUID]
    version_no: Mapped[int]
    status: Mapped[str] = mapped_column(String(12))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # 发布时引用的规则条目：编号 → 内容指纹；规则库换版时用来判断有没有改动
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql("'{}'"), default=dict)
    created_at: Mapped[datetime]
    published_at: Mapped[datetime | None]


class RuleLessonStat(Base):
    """每个单元每个营业日的次数（S31），不记是谁。"""

    __tablename__ = "rule_lesson_stat"
    __table_args__ = ({"schema": SCHEMA},)

    step_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.rule_lesson_step.id", ondelete="CASCADE"), primary_key=True
    )
    business_day: Mapped[date] = mapped_column(primary_key=True)
    seen: Mapped[int] = mapped_column(Integer, server_default=sql("0"), default=0)
    example: Mapped[int] = mapped_column(Integer, server_default=sql("0"), default=0)
    asked: Mapped[int] = mapped_column(Integer, server_default=sql("0"), default=0)
    staff: Mapped[int] = mapped_column(Integer, server_default=sql("0"), default=0)


class RuleLessonTest(Base):
    """学完会不会：测试题和最近一次结果（S31）。和发布前测试分开，不影响发布。"""

    __tablename__ = "rule_lesson_test"
    __table_args__ = (
        UniqueConstraint("kb_id", "position"),
        CheckConstraint("grade IN ('RIGHT', 'WRONG', 'MISS')", name="grade"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id", ondelete="CASCADE"))
    position: Mapped[int]
    question: Mapped[str] = mapped_column(String(200))
    expect: Mapped[str] = mapped_column(Text)
    refs: Mapped[list[str]] = mapped_column(JSONB)
    # 按哪一种桌况作答：{"players": 4, "exts": [...]}
    when: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql("'{}'"), default=dict)
    answer: Mapped[str | None] = mapped_column(Text)
    grade: Mapped[str | None] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(String(300))


class RuleFigure(Base):
    """规则书里没有可靠读出的插图或表格（S24c）。草稿发布前，店长要逐个补录或标为不用补录。"""

    __tablename__ = "rule_figure"
    __table_args__ = (
        UniqueConstraint("kb_id", "position"),
        CheckConstraint("status IN ('ADDED', 'DONE')", name="status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id", ondelete="CASCADE"))
    position: Mapped[int]
    source_id: Mapped[uuid.UUID]  # 截图用；来源可能已被删除，所以不加外键
    doc: Mapped[str] = mapped_column(String(32))
    page: Mapped[int]
    box: Mapped[list[int]] = mapped_column(JSONB)  # 千分比坐标
    is_table: Mapped[bool] = mapped_column(Boolean)  # 已读进小节的表格，只需核对
    text: Mapped[str] = mapped_column(Text)  # 识别草稿，常有错行
    status: Mapped[str | None] = mapped_column(String(8))
