"""STR 门店模块的表（schema: str）。字段说明见 docs/architecture/erd.md §2。"""

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "str"

IN_SERVICE = "IN_SERVICE"
MAINTENANCE = "MAINTENANCE"
TAG_ACTIVE = "ACTIVE"
TAG_REVOKED = "REVOKED"


class Store(Base):
    """门店。S1 起门店 ID 由编号生成（app.core.store.store_id_for_code）。"""

    __tablename__ = "store"
    __table_args__ = (
        CheckConstraint("quote_hold_minutes BETWEEN 1 AND 120", name="quote_hold_minutes"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    timezone: Mapped[str] = mapped_column(String(64), server_default="Asia/Shanghai")
    address: Mapped[str | None] = mapped_column(String(200))
    contact_phone: Mapped[str | None] = mapped_column(String(32))  # 门店电话，不是个人资料
    # {"mon": {"open": "12:00", "close": "02:00"} | null, ...}；close <= open 表示跨午夜
    business_hours: Mapped[dict[str, Any]]
    # 营业日切日时刻：早于它的时刻算前一个营业日（billing-rules §2.2）
    business_day_cutoff: Mapped[time] = mapped_column(Time, server_default=text("'06:00'"))
    # 结账报价保留分钟数（core-flow R12，默认 10）
    quote_hold_minutes: Mapped[int] = mapped_column(server_default="10")
    # 店铺 logo（店长后台上传，替换默认的占位标）：前端先缩到 ≤512px 再传，存库里随备份走；
    # 只收 PNG / JPEG / WebP（不收 SVG，避免脚本）。
    # logo_version 每次更换 +1，用作图片地址的缓存参数。
    logo_mime: Mapped[str | None] = mapped_column(String(32))
    logo_data: Mapped[bytes | None] = mapped_column(LargeBinary)
    logo_version: Mapped[int] = mapped_column(server_default="0")
    # 全局强调色编号（S25），色值在 packages/design-tokens
    accent: Mapped[str] = mapped_column(String(16), server_default="indigo")
    version: Mapped[int] = mapped_column(server_default="1")
    # 地图版本：整张图替换保存时校验（S10b）
    layout_version: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class TableType(Base):
    """桌型：价格按"日类型 × 桌型"配置（billing-rules）。"""

    __tablename__ = "table_type"
    __table_args__ = (UniqueConstraint("store_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store.id"))
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(32))
    sort: Mapped[int] = mapped_column(server_default="0")


class StoreTable(Base):
    """桌位。只保存是否停用；"占用"由 SES 的桌位会话推导。只能停用，不能删除。"""

    __tablename__ = "store_table"
    __table_args__ = (
        UniqueConstraint("store_id", "code"),
        Index(
            "uq_store_table_short_name",
            "store_id",
            "short_name",
            unique=True,
            postgresql_where=text("short_name IS NOT NULL"),
        ),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint(
            f"service_status IN ('{IN_SERVICE}', '{MAINTENANCE}')", name="service_status"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store.id"))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(32))
    short_name: Mapped[str | None] = mapped_column(String(8))  # 简称，用作访客编号前缀（R35）
    capacity: Mapped[int]
    zone: Mapped[str | None] = mapped_column(String(32))
    table_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.table_type.id"))
    service_status: Mapped[str] = mapped_column(String(16), server_default=IN_SERVICE)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class ShelfZone(Base):
    """货架与层：两级（R001 → R001-L02）。"""

    __tablename__ = "shelf_zone"
    __table_args__ = (UniqueConstraint("store_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store.id"))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(32))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{SCHEMA}.shelf_zone.id"))


class TableTag(Base):
    """桌位入口标签（二维码 / NFC，两者等价，ADR 0006）。只存令牌哈希；更换时旧标签立即失效。"""

    __tablename__ = "table_tag"
    __table_args__ = (
        Index("uq_table_tag_token_hash", "token_hash", unique=True),
        Index(
            "uq_table_tag_active_kind",
            "table_id",
            "kind",
            unique=True,
            postgresql_where=text(f"status = '{TAG_ACTIVE}'"),
        ),
        CheckConstraint("kind IN ('QR', 'NFC')", name="kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    table_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store_table.id"))
    kind: Mapped[str] = mapped_column(String(8))
    token_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default=TAG_ACTIVE)
    issued_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


LAYOUT_KINDS = (
    "TABLE",
    "SHELF",
    "WALL",
    "DOOR",
    "LABEL",
    "ROOM",
    "STAIRS",
    "PLANT",
    "DESK",
    "WINDOW",
)
TABLE_SHAPES = ("RECT", "ROUND")


class LayoutFloor(Base):
    """地图的一层楼（S14b）。和元素一起整张图替换保存。"""

    __tablename__ = "layout_floor"
    __table_args__ = (UniqueConstraint("store_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store.id"))
    code: Mapped[str] = mapped_column(String(8))
    name: Mapped[str | None] = mapped_column(String(16))
    sort: Mapped[int] = mapped_column(server_default="0")


class LayoutElement(Base):
    """门店二维地图上的一个矩形（网格坐标，STR-05；S14b 起分楼层、桌形、旋转）。整张图替换保存。"""

    __tablename__ = "layout_element"
    __table_args__ = (
        CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in LAYOUT_KINDS) + ")", name="kind"),
        CheckConstraint("x >= 0 AND y >= 0 AND w >= 1 AND h >= 1", name="geometry"),
        CheckConstraint("(kind IN ('TABLE', 'SHELF')) = (ref_id IS NOT NULL)", name="ref_by_kind"),
        CheckConstraint(
            "shape IS NULL OR (kind = 'TABLE' AND shape IN ('RECT', 'ROUND'))", name="shape"
        ),
        CheckConstraint("rotation >= 0 AND rotation < 360 AND rotation % 15 = 0", name="rotation"),
        Index(
            "uq_layout_element_ref",
            "store_id",
            "ref_id",
            unique=True,
            postgresql_where=text("ref_id IS NOT NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.store.id"))
    kind: Mapped[str] = mapped_column(String(8))
    ref_id: Mapped[uuid.UUID | None]  # 桌位或货架 ID（TABLE / SHELF）
    label: Mapped[str | None] = mapped_column(String(16))
    x: Mapped[int]
    y: Mapped[int]
    w: Mapped[int]
    h: Mapped[int]
    floor: Mapped[str] = mapped_column(String(8), server_default="1F")  # 楼层编号（S14b）
    shape: Mapped[str | None] = mapped_column(String(8))  # 只有桌位：RECT / ROUND
    rotation: Mapped[int] = mapped_column(server_default="0")  # 0~345，15 的倍数
