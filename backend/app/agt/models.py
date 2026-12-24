"""AGT 门店助手的表（schema: agt）。规则见 docs/domain/store-assistant.md。

费用用整数微元（1 元 = 1,000,000 微元），是模型调用成本，不属于资金流水；账本只追加。
运行记录（agt_turn、agt_step）不存提问和回答原文，也不存使用者编号（只存哈希）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "agt"

# 身份类别（store-assistant §2）
VISITOR, SEATED, STAFF, MANAGER = "VISITOR", "SEATED", "STAFF", "MANAGER"
STORE_KEY = "*"  # 全店汇总行（不含店长）

# 一轮的去向
BASIC, RULE, AGENT, LIMIT = "BASIC", "RULE", "AGENT", "LIMIT"
RUNNING, DONE, STOPPED, FAILED = "RUNNING", "DONE", "STOPPED", "FAILED"

# 账本
RESERVE, SETTLE = "RESERVE", "SETTLE"
REF_RUL, REF_AGT, REF_MIGRATED = "RUL", "AGT", "RUL_MIGRATED"

# 待确认卡片（S27b，store-assistant §4）
PROPOSED, CONFIRMED, CANCELLED = "PROPOSED", "CONFIRMED", "CANCELLED"

# 店长工作台（S27d）：会话条目、后台任务
ASK, STEP, ANSWER, RESULT, CARD, LINK, JOB, NOTE = (
    "ASK",
    "STEP",
    "ANSWER",
    "RESULT",
    "CARD",
    "LINK",
    "JOB",
    "NOTE",
)
QUEUED, JOB_RUNNING, JOB_DONE, JOB_FAILED, JOB_CANCELLED = (
    "QUEUED",
    "RUNNING",
    "DONE",
    "FAILED",
    "CANCELLED",
)


class AgtTurn(Base):
    """一轮的运行记录。同一人同时只能有一轮在跑（部分唯一索引）。"""

    __tablename__ = "agt_turn"
    __table_args__ = (
        Index(
            "uq_agt_turn_running",
            "store_id",
            "subject_key",
            unique=True,
            postgresql_where=sql("status = 'RUNNING'"),
        ),
        UniqueConstraint("store_id", "subject_key", "idempotency_key"),
        Index("ix_agt_turn_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    subject_kind: Mapped[str] = mapped_column(String(8))
    subject_key: Mapped[str] = mapped_column(String(64))
    business_day: Mapped[date]
    idempotency_key: Mapped[str] = mapped_column(String(128))
    route: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(8))
    stop_reason: Mapped[str | None] = mapped_column(String(32))
    steps: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    tokens_in: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    tokens_cached: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    tokens_out: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    cost_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))
    # 重复提交时原样返回；只存给界面的结构化结果，不含提问
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    cards: Mapped[int] = mapped_column(Integer, server_default=sql("0"))  # S27b 本轮出的卡片数
    session_id: Mapped[uuid.UUID | None]  # S27d 工作台的轮次
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class AgtStep(Base):
    """一轮里的每一步：调用模型或调用工具。不存参数和结果原文。"""

    __tablename__ = "agt_step"
    __table_args__ = (UniqueConstraint("turn_id", "seq"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    turn_id: Mapped[uuid.UUID]
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))  # MODEL / TOOL
    tool: Mapped[str | None] = mapped_column(String(48))
    outcome: Mapped[str] = mapped_column(String(8))  # OK / DENIED / INVALID / ERROR
    reason_code: Mapped[str | None] = mapped_column(String(48))
    duration_ms: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    cost_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))


class AgtCostLedger(Base):
    """费用账本，只追加（数据库触发器禁止修改和删除）。同一次调用的预留、结算各只有一条。"""

    __tablename__ = "agt_cost_ledger"
    __table_args__ = (
        UniqueConstraint("ref_type", "ref_id", "entry"),
        CheckConstraint("amount_micro >= 0", name="non_negative"),
        Index("ix_agt_cost_ledger_day", "store_id", "business_day"),
        Index("ix_agt_cost_ledger_turn", "turn_id"),  # S30：每轮收尾时查
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    business_day: Mapped[date]
    subject_kind: Mapped[str] = mapped_column(String(8))
    subject_key: Mapped[str] = mapped_column(String(64))
    entry: Mapped[str] = mapped_column(String(8))
    amount_micro: Mapped[int] = mapped_column(BigInteger)
    ref_type: Mapped[str] = mapped_column(String(16))
    ref_id: Mapped[uuid.UUID]
    turn_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]


class AgtDailyCost(Base):
    """每人每天、全店每天（subject_key='*'，不含店长）的费用汇总。检查上限时锁这一行。"""

    __tablename__ = "agt_daily_cost"
    __table_args__ = (
        CheckConstraint("reserved_micro >= 0 AND settled_micro >= 0", name="non_negative"),
        {"schema": SCHEMA},
    )

    store_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    business_day: Mapped[date] = mapped_column(primary_key=True)
    subject_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject_kind: Mapped[str] = mapped_column(String(8))
    reserved_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))
    settled_micro: Mapped[int] = mapped_column(BigInteger, server_default=sql("0"))


class AgtMessage(Base):
    """本人的门店助手对话，只用来给模型带上下文。

    保留期、注销删除同规则问答（rules-assistant §8）。
    """

    __tablename__ = "agt_message"
    __table_args__ = (
        Index("ix_agt_message_chat", "user_id", "chat_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    question: Mapped[str] = mapped_column(Text)  # 已去掉手机号等（S30）
    answer_text: Mapped[str] = mapped_column(Text)
    chat_id: Mapped[str | None] = mapped_column(String(64))  # S30：同一次对话的编号
    route: Mapped[str | None] = mapped_column(String(8))  # S30：BASIC / RULE / AGENT / LIMIT
    edition_id: Mapped[uuid.UUID | None]  # S30：当时选的桌游版本，不建外键
    created_at: Mapped[datetime]


class AgtCard(Base):
    """待确认卡片（S27b）。确认后由用户自己的客户端调用原接口执行，幂等键就是卡片编号。

    params 只有编号和枚举，display 只有卡片上显示的公开内容；都不含个人信息。
    过期不改状态，读取和确认时比较 expires_at。
    """

    __tablename__ = "agt_card"
    __table_args__ = (
        CheckConstraint("status IN ('PROPOSED', 'CONFIRMED', 'CANCELLED')", name="status"),
        Index("ix_agt_card_turn", "store_id", "turn_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    turn_id: Mapped[uuid.UUID]
    subject_key: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(24))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    display: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12))
    result: Mapped[str | None] = mapped_column(String(64))  # OK / 原接口错误码
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]
    reported_at: Mapped[datetime | None]
    session_id: Mapped[uuid.UUID | None]  # S27d 工作台出的卡片


class AgtSession(Base):
    """店长工作台的会话（S27d）。只有创建者本人能看，店长也不能看别人的。

    holder / held_at：正在用它的浏览器窗口；别的窗口在有效期内只读。
    """

    __tablename__ = "agt_session"
    __table_args__ = (
        Index("ix_agt_session_owner", "store_id", "owner_staff_id", "last_used_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    owner_staff_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime]
    last_used_at: Mapped[datetime]
    archived_at: Mapped[datetime | None]
    holder: Mapped[str | None] = mapped_column(String(36))
    held_at: Mapped[datetime | None]


class AgtEntry(Base):
    """会话里的一条：提问、工具步骤、回答、分析结果、卡片、页面入口、任务、提示。

    工作台保存原文（店长要回看，S27d spec §5）；data 保存前已去掉个人信息字段。
    """

    __tablename__ = "agt_entry"
    __table_args__ = (
        UniqueConstraint("session_id", "seq"),
        Index("ix_agt_entry_turn", "turn_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID]
    turn_id: Mapped[uuid.UUID | None]
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]


class AgtFile(Base):
    """工作台上传的文件。文件本身在 AGT_FILE_DIR，库里只有元数据。"""

    __tablename__ = "agt_file"
    __table_args__ = (Index("ix_agt_file_session", "session_id"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    session_id: Mapped[uuid.UUID]
    owner_staff_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(120))
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(BigInteger)
    path: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class AgtJob(Base):
    """工作台的后台任务。结果只在最后一步一次写入，重试不会留下一半的数据。"""

    __tablename__ = "agt_job"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED')", name="status"
        ),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress"),
        Index("ix_agt_job_owner", "store_id", "owner_staff_id", "created_at"),
        Index("ix_agt_job_status", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    session_id: Mapped[uuid.UUID | None]
    owner_staff_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(10))
    progress: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    step_text: Mapped[str | None] = mapped_column(String(80))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    seen_at: Mapped[datetime | None]
