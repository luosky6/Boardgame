"""RSV 预约模块的表（schema: rsv）。字段说明见 docs/architecture/erd.md §7。

只保存用户 ID，不保存昵称、手机号；电话预定的备注只写简短说明（硬性规则 9）。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "rsv"

# 预约状态（state-machines §7）
PENDING = "PENDING"  # 待付押金
CONFIRMED = "CONFIRMED"
CANCELLED = "CANCELLED"
ARRIVED = "ARRIVED"
NO_SHOW = "NO_SHOW"
STATUSES = (PENDING, CONFIRMED, CANCELLED, ARRIVED, NO_SHOW)
ACTIVE = (PENDING, CONFIRMED)

# 取消方
BY_USER = "USER"
BY_STAFF = "STAFF"
BY_SYSTEM = "SYSTEM"


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


_ACTIVE_SQL = text(_in("status", ACTIVE))


class Reservation(Base):
    """一条预约。时段 [start_at, end_at)；指定桌位只由店员操作。"""

    __tablename__ = "reservation"
    __table_args__ = (
        CheckConstraint(_in("status", STATUSES), name="status"),
        CheckConstraint("end_at > start_at", name="time_range"),
        CheckConstraint("party_size >= 1", name="party_size_positive"),
        CheckConstraint("deposit_fen >= 0", name="deposit_non_negative"),
        CheckConstraint(
            "cancelled_by IS NULL OR cancelled_by IN ('USER', 'STAFF', 'SYSTEM')",
            name="cancelled_by",
        ),
        Index("ix_reservation_store_start", "store_id", "start_at"),
        Index("ix_reservation_user", "user_id", "status"),
        Index(
            "ix_reservation_held_table",
            "held_table_id",
            "start_at",
            postgresql_where=_ACTIVE_SQL,
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID | None]  # 电话预定可不关联顾客
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    party_size: Mapped[int]
    wish_title_ids: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    held_table_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    deposit_fen: Mapped[int] = mapped_column(server_default="0")
    deposit_order_id: Mapped[uuid.UUID | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    cancelled_by: Mapped[str | None] = mapped_column(String(8))
    arrived_table_session_id: Mapped[uuid.UUID | None]
    status_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]  # 店员代建时的员工 ID
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")
