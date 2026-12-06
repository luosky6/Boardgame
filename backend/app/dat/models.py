"""DAT 数据模块的表（schema: dat）。字段说明见 docs/architecture/erd.md §10。

埋点只存 ID 和少量业务 ID，不存个人资料（硬性规则 9，tracking.md §2）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint, text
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


# ---------- 获客渠道与营销活动（S13a，DAT-03） ----------


class Campaign(Base):
    """营销活动：只用来给渠道分组，日期仅作展示和筛选。不删除。"""

    __tablename__ = "campaign"
    __table_args__ = ({"schema": SCHEMA},)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(32))
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class Channel(Base):
    """获客渠道：链接 /c/<code>。编号建后不改；不删除，只停用。"""

    __tablename__ = "channel"
    __table_args__ = (
        UniqueConstraint("store_id", "code", name="uq_channel_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(32))
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{SCHEMA}.campaign.id"))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class Acquisition(Base):
    """新用户的第一次来源（first-touch）：每个新用户一条（没有来源时 channel_id 为空），
    用于渠道报表的新用户数与占比；注销时删除。"""

    __tablename__ = "acquisition"
    __table_args__ = (
        Index("ix_acquisition_channel", "channel_id", "attributed_at"),
        Index("ix_acquisition_store_at", "store_id", "attributed_at"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{SCHEMA}.channel.id"))
    attributed_at: Mapped[datetime]


# ---------- 外部数据（S13d，DAT-09） ----------

WEATHER_KINDS = ("SUNNY", "CLOUDY", "RAIN", "SNOW", "OTHER")
SCHOOL_KINDS = ("TERM", "EXAM", "VACATION")


class WeatherDay(Base):
    """一个营业日的天气（来源 EXTERNAL）：手工、导入或适配器写入；适配器不覆盖手工和导入的。"""

    __tablename__ = "weather_day"
    __table_args__ = (
        UniqueConstraint("store_id", "day", name="uq_weather_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    day: Mapped[date]
    kind: Mapped[str] = mapped_column(String(8))
    temp_high: Mapped[int | None]
    temp_low: Mapped[int | None]
    precipitation: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(8))  # MANUAL / IMPORT / ADAPTER
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime]


class SchoolPeriod(Base):
    """校历时段（含首尾两天）：同类型不重叠；假期不与上课、考试周重叠。"""

    __tablename__ = "school_period"
    __table_args__ = (
        Index("ix_school_period_store", "store_id", "start_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8))
    start_day: Mapped[date]
    end_day: Mapped[date]
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")
