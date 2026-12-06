"""DAT 数据模块的表（schema: dat）。字段说明见 docs/architecture/erd.md §10。

埋点只存 ID 和少量业务 ID，不存个人资料（硬性规则 9，tracking.md §2）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "dat"


class MetricDefinition(Base):
    """指标字典（DAT-04）：(code, version) 唯一，只追加；当前版本 = 最大 version。"""

    __tablename__ = "metric_definition"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_metric_definition_version"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40))
    version: Mapped[int]
    name: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(16))
    unit: Mapped[str] = mapped_column(String(16))
    definition: Mapped[str] = mapped_column(String(400))
    sources: Mapped[list[str]] = mapped_column(ARRAY(String(24)))
    effective_from: Mapped[date]
    created_at: Mapped[datetime]


class AnalyticsEvent(Base):
    """前端埋点原始记录（DAT-02）：id 由客户端生成，重复上报只存一条。"""

    __tablename__ = "analytics_event"
    __table_args__ = (
        Index("ix_analytics_event_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    event_name: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime]
    received_at: Mapped[datetime]
    business_day: Mapped[date]
    clock_skewed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    user_id: Mapped[uuid.UUID | None]
    client_id: Mapped[str] = mapped_column(String(64))
    app: Mapped[str] = mapped_column(String(24))
    page_id: Mapped[str | None] = mapped_column(String(16))
    entry: Mapped[str | None] = mapped_column(String(16))
    props: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    app_version: Mapped[str | None] = mapped_column(String(32))


class AnalyticsDaily(Base):
    """埋点按营业日汇总（原始记录清理后仍保留）。"""

    __tablename__ = "analytics_daily"
    __table_args__ = (
        UniqueConstraint(
            "store_id", "business_day", "app", "event_name", "page_id", name="uq_analytics_daily"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    business_day: Mapped[date]
    app: Mapped[str] = mapped_column(String(24))
    event_name: Mapped[str] = mapped_column(String(32))
    page_id: Mapped[str] = mapped_column(String(16), server_default="")  # 空串 = 无页面
    events: Mapped[int]
    clients: Mapped[int]
    updated_at: Mapped[datetime]


class PersonalReport(Base):
    """顾客月度 / 年度报告快照（DAT-11，S9b）：注销时删除。period = YYYY-MM 或 YYYY。"""

    __tablename__ = "personal_report"
    __table_args__ = (
        UniqueConstraint("user_id", "period", name="uq_personal_report_period"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    period: Mapped[str] = mapped_column(String(7))
    kind: Mapped[str] = mapped_column(String(8))  # MONTH / YEAR
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    generated_at: Mapped[datetime]


QUALITY_KINDS = (
    "LONG_SEAT",
    "OPEN_PAST_DAY",
    "EVENT_FAILED",
    "JOB_FAILING",
    "TRACK_SKEW",
    "BACKUP_STALE",
)
ISSUE_OPEN, ISSUE_RESOLVED, ISSUE_IGNORED = "OPEN", "RESOLVED", "IGNORED"


class QualityIssue(Base):
    """数据质量问题（DAT-05，S9c spec §3.2）：(种类, 关联对象) 唯一，扫描幂等。

    说明里只放 ID 和数字。
    """

    __tablename__ = "quality_issue"
    __table_args__ = (
        UniqueConstraint("store_id", "kind", "ref_id", name="uq_quality_issue_ref"),
        Index("ix_quality_issue_status", "store_id", "status", "first_seen_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    ref_type: Mapped[str] = mapped_column(String(16))
    ref_id: Mapped[str] = mapped_column(String(64))
    business_day: Mapped[date | None]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(16), server_default=ISSUE_OPEN)
    first_seen_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]
    ignore_reason: Mapped[str | None] = mapped_column(String(200))
