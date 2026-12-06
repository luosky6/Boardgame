"""IOT 模块的表（schema: iot）。字段说明见 docs/architecture/erd.md §11。

观测只是"看到了什么"，与业务状态分开：推断结果不改在桌记录、库存状态和计费（rfid.md §3）。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "iot"

ZONE_KINDS = ("TABLE", "SHELF", "OTHER")
TAG_STATES = ("UNKNOWN", "CANDIDATE", "CONFIRMED", "MISSING", "UNCERTAIN")
SUG_OPEN, SUG_ACCEPTED, SUG_DISMISSED, SUG_EXPIRED = "OPEN", "ACCEPTED", "DISMISSED", "EXPIRED"


class Device(Base):
    """读写器 / 网关。上报密钥只存哈希；offline 是离线事件的去重标记。"""

    __tablename__ = "device"
    __table_args__ = (
        Index("uq_device_code", "store_id", "code", unique=True),
        Index("uq_device_key", "key_hash", unique=True),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    key_hash: Mapped[str] = mapped_column(String(64))
    last_heartbeat_at: Mapped[datetime | None]
    last_seen_at: Mapped[datetime | None]  # 心跳或观测，取较晚的
    offline: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class ReadZone(Base):
    """读取区域：TABLE 关联桌位（STR，不建外键），SHELF 关联货架层（I5 用）。"""

    __tablename__ = "read_zone"
    __table_args__ = (
        Index("uq_read_zone_code", "store_id", "code", unique=True),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8))
    table_id: Mapped[uuid.UUID | None]
    shelf_zone_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class AntennaPort(Base):
    """天线端口 → 区域。一个端口只对应一个区域。"""

    __tablename__ = "antenna_port"
    __table_args__ = ({"schema": SCHEMA},)

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.device.id"), primary_key=True
    )
    port: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.read_zone.id"))


class IngestBatch(Base):
    """上报批次：同一设备同一批号只处理一次，重放返回第一次的结果。"""

    __tablename__ = "ingest_batch"
    __table_args__ = (
        Index("ix_ingest_batch_received", "received_at"),
        {"schema": SCHEMA},
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.device.id"), primary_key=True
    )
    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    received_at: Mapped[datetime]
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Observation(Base):
    """原始观测（保留期见设置，到期删除）。"""

    __tablename__ = "observation"
    __table_args__ = (
        Index("ix_observation_epc_at", "store_id", "epc", "read_at"),
        Index("ix_observation_received", "received_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    store_id: Mapped[uuid.UUID]
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.device.id"))
    port: Mapped[int] = mapped_column(SmallInteger)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.read_zone.id"))
    epc: Mapped[str] = mapped_column(String(64))
    rssi: Mapped[int] = mapped_column(SmallInteger)
    read_at: Mapped[datetime]
    received_at: Mapped[datetime]


class TagState(Base):
    """每个已登记标签的推断状态（观测状态，不是业务状态）。"""

    __tablename__ = "tag_state"
    __table_args__ = ({"schema": SCHEMA},)

    store_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    epc: Mapped[str] = mapped_column(String(64), primary_key=True)
    copy_id: Mapped[uuid.UUID]
    state: Mapped[str] = mapped_column(String(10))
    state_since: Mapped[datetime]
    candidate_zone_id: Mapped[uuid.UUID | None]
    candidate_since: Mapped[datetime | None]
    confirmed_zone_id: Mapped[uuid.UUID | None]
    confirmed_at: Mapped[datetime | None]
    last_seen_at: Mapped[datetime | None]
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    updated_at: Mapped[datetime]


class Suggestion(Base):
    """影子模式的登记建议：同一盒同时只有一条未处理的。"""

    __tablename__ = "suggestion"
    __table_args__ = (
        Index(
            "uq_suggestion_open_copy",
            "copy_id",
            unique=True,
            postgresql_where=text(f"status = '{SUG_OPEN}'"),
        ),
        Index("ix_suggestion_store_created", "store_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    copy_id: Mapped[uuid.UUID]
    epc: Mapped[str] = mapped_column(String(64))
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.read_zone.id"))
    table_id: Mapped[uuid.UUID]
    table_session_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(10))
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[str | None] = mapped_column(String(64))
    close_reason: Mapped[str | None] = mapped_column(String(100))
    misread: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
