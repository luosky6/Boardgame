"""PLT 模块的表（schema: plt）。字段说明见 docs/architecture/erd.md §9。"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "plt"


class Outbox(Base):
    """业务事务内写入的领域事件，提交后由分发器投递。"""

    __tablename__ = "outbox"
    __table_args__ = (
        Index("ix_outbox_pending", "status", "next_attempt_at", "occurred_at"),
        Index("ix_outbox_entity", "entity_key", "occurred_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[int]
    store_id: Mapped[uuid.UUID | None]
    entity_key: Mapped[str | None] = mapped_column(String(128))
    occurred_at: Mapped[datetime]
    payload: Mapped[dict[str, Any]]
    envelope: Mapped[dict[str, Any]]
    # PENDING / DONE / FAILED
    status: Mapped[str] = mapped_column(String(16), server_default="PENDING")
    attempts: Mapped[int] = mapped_column(server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    published_at: Mapped[datetime | None]


class ConsumedEvent(Base):
    """订阅者已处理过的事件，保证订阅者幂等。"""

    __tablename__ = "consumed_event"
    __table_args__ = {"schema": SCHEMA}

    consumer: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    consumed_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class IdempotencyRecord(Base):
    """接口幂等键。与业务写入在同一事务内插入和更新。"""

    __tablename__ = "idempotency_record"
    __table_args__ = (
        UniqueConstraint("scope", "key"),
        # 清理个人资料时只看还没清过的（S49）
        Index(
            "ix_idempotency_record_uncleaned",
            "created_at",
            postgresql_where=text("cleaned_at IS NULL"),
        ),
        # 注销时按操作人找记录：范围名以 ":<用户编号>" 结尾（S49）
        Index("ix_idempotency_record_actor", text('"right"(scope, 37)')),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(128))
    key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int | None]
    response_body: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    cleaned_at: Mapped[datetime | None]  # 响应里的昵称、头像、手机号已清掉的时间（S49）


class AuditLog(Base):
    """审计日志：只追加，数据库触发器禁止修改和删除。"""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_target", "target_type", "target_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID | None]
    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    before: Mapped[dict[str, Any] | None]
    after: Mapped[dict[str, Any] | None]
    request_id: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime]


class ConfigVersion(Base):
    """规则配置的版本。已发布的版本不能修改，只能新建版本。"""

    __tablename__ = "config_version"
    __table_args__ = (
        UniqueConstraint("store_id", "key", "version_no", postgresql_nulls_not_distinct=True),
        Index("ix_config_version_lookup", "key", "store_id", "effective_from"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID | None]  # 为空表示全局默认
    key: Mapped[str] = mapped_column(String(128))
    version_no: Mapped[int]
    value: Mapped[dict[str, Any]]
    effective_from: Mapped[datetime]
    # DRAFT / PUBLISHED / RETIRED
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class JobState(Base):
    """调度器的任务状态：记录上次开始时间，防止多实例重复执行。"""

    __tablename__ = "job_state"
    __table_args__ = {"schema": SCHEMA}

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_started_at: Mapped[datetime]
    last_finished_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)


class Notification(Base):
    """站内通知与外部推送记录（PLT-02，S8a）。payload 不含个人资料。

    recipient_type：STAFF_ALL（全体店员）/ STAFF（某店员）/ USER（顾客）；
    channel：IN_APP（站内）/ GROUP_BOT（群机器人）/ SUBSCRIBE_MSG（订阅消息）。
    """

    __tablename__ = "notification"
    __table_args__ = (
        Index("ix_notification_recipient", "store_id", "recipient_type", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    recipient_type: Mapped[str] = mapped_column(String(16))
    recipient_id: Mapped[uuid.UUID | None]
    channel: Mapped[str] = mapped_column(String(16))
    template: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(String(8))  # SENT / FAILED
    created_at: Mapped[datetime]


class NotificationCursor(Base):
    """店员的已读位置：created_at 不晚于 read_at 的站内通知算已读。"""

    __tablename__ = "notification_cursor"
    __table_args__ = {"schema": SCHEMA}

    staff_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    read_at: Mapped[datetime]


class SysDictType(Base):
    """数据字典的类型（S28c，PLT-12）。只由迁移写入，店长不能增删。"""

    __tablename__ = "sys_dict_type"
    __table_args__ = (
        CheckConstraint("color_mode IN ('EDITABLE', 'LOCKED', 'NONE')", name="color_mode"),
        {"schema": SCHEMA},
    )

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    module: Mapped[str] = mapped_column(String(8))
    extendable: Mapped[bool] = mapped_column(server_default=text("false"))
    color_mode: Mapped[str] = mapped_column(String(16))
    sort: Mapped[int] = mapped_column(server_default="0")


class SysDictData(Base):
    """数据字典的值：键值归程序，名称和颜色归店长（ADR 0016）。不删除，只停用。"""

    __tablename__ = "sys_dict_data"
    __table_args__ = (
        CheckConstraint(
            "color IS NULL OR color IN ('gray', 'brand', 'green', 'orange', 'red', 'violet')",
            name="color",
        ),
        CheckConstraint("active OR NOT required", name="required"),
        Index(
            "uq_sys_dict_data_label",
            "type_code",
            "label",
            unique=True,
            postgresql_where=text("active"),
        ),
        {"schema": SCHEMA},
    )

    type_code: Mapped[str] = mapped_column(
        String(48), ForeignKey(f"{SCHEMA}.sys_dict_type.code"), primary_key=True
    )
    value: Mapped[str] = mapped_column(String(32), primary_key=True)
    label: Mapped[str] = mapped_column(String(20))
    label_en: Mapped[str | None] = mapped_column(String(40))
    label_ja: Mapped[str | None] = mapped_column(String(40))
    color: Mapped[str | None] = mapped_column(String(8))
    sort: Mapped[int] = mapped_column(server_default="0")
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    is_system: Mapped[bool] = mapped_column(server_default=text("false"))
    required: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default="1")
    updated_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
