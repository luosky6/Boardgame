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

PITFALL = "PITFALL"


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


class RuleSection(Base):
    """规则小节：原文按标题切出的一段。covers 不为空表示它是成组步骤的合并版。"""

    __tablename__ = "rule_section"
    __table_args__ = (UniqueConstraint("kb_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    code: Mapped[str] = mapped_column(String(32))
    doc: Mapped[str] = mapped_column(String(32))
    page: Mapped[int]
    title: Mapped[str] = mapped_column(String(128))
    text: Mapped[str] = mapped_column(Text)
    covers: Mapped[list[str]] = mapped_column(JSONB, server_default=sql("'[]'"))


class RulePatch(Base):
    """补丁卡：勘误、FAQ、易错点、没写清楚。优先于原文。"""

    __tablename__ = "rule_patch"
    __table_args__ = (UniqueConstraint("kb_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.rule_kb.id"))
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(12))  # ERRATA / FAQ / PITFALL / UNCLEAR
    text: Mapped[str] = mapped_column(Text)
    basis: Mapped[str] = mapped_column(String(128))  # 依据，显示给用户
    source_level: Mapped[str] = mapped_column(String(1))  # A / B
    status: Mapped[str] = mapped_column(String(12))  # AUTO / STAFF / UNCLEAR / PENDING
    sections: Mapped[list[str]] = mapped_column(JSONB)  # 挂靠的小节编号
    # 被取代的原文：[{"section": 编号, "text": 原句}]
    supersedes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=sql("'[]'"))


class RuleSource(Base):
    """店长在工作台确认过的规则来源（S27f）：只登记链接，或同时把 PDF 存到服务器。

    文件在 AGT_FILE_DIR/<门店>/rules/<编号>；没有下载的 size、sha256 为空。还不参与规则问答。
    """

    __tablename__ = "rule_source"
    __table_args__ = (
        UniqueConstraint("store_id", "title_id", "url"),
        CheckConstraint("(size IS NULL) = (sha256 IS NULL)", name="file"),
        CheckConstraint("(kind = 'REPLY') = (level = 'B') AND level IN ('A', 'B')", name="level"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID]  # GAM 的作品，不建外键
    kind: Mapped[str] = mapped_column(String(12))  # 字典 rul.source_kind
    level: Mapped[str] = mapped_column(String(1))  # A / B，由 kind 决定
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(1000))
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
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
