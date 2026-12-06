"""RSV 预约模块的表（schema: rsv）。字段说明见 docs/architecture/erd.md §7。

只保存用户 ID，不保存昵称、手机号；电话预定的备注只写简短说明（硬性规则 9）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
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


# ---------- 拼团（S7b） ----------

PARTY_OPEN = "OPEN"
PARTY_CONFIRMED = "CONFIRMED"
PARTY_CANCELLED = "CANCELLED"
PARTY_COMPLETED = "COMPLETED"
PARTY_STATUSES = (PARTY_OPEN, PARTY_CONFIRMED, PARTY_CANCELLED, PARTY_COMPLETED)
PARTY_ACTIVE = (PARTY_OPEN, PARTY_CONFIRMED)
EXPERIENCES = ("ANY", "PLAYED", "EXPERT")
JOINED = "JOINED"
LEFT = "LEFT"


class Party(Base):
    """拼团。发起人自动是第一个成员；member_count 是 JOINED 成员数的缓存（在行锁内维护）。"""

    __tablename__ = "party"
    __table_args__ = (
        CheckConstraint(_in("status", PARTY_STATUSES), name="status"),
        CheckConstraint(_in("experience", EXPERIENCES), name="experience"),
        CheckConstraint("end_at > start_at", name="time_range"),
        CheckConstraint("min_size >= 2 AND min_size <= max_size", name="size_range"),
        CheckConstraint("member_count >= 0 AND member_count <= max_size", name="member_count"),
        CheckConstraint(
            "cancelled_by IS NULL OR cancelled_by IN ('USER', 'STAFF', 'SYSTEM')",
            name="cancelled_by",
        ),
        Index("ix_party_store_start", "store_id", "start_at"),
        Index("ix_party_organizer", "organizer_user_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    organizer_user_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID | None]  # 空 = 开放式
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    min_size: Mapped[int]
    max_size: Mapped[int]
    experience: Mapped[str] = mapped_column(String(8), server_default="ANY")
    beginner_friendly: Mapped[bool] = mapped_column(server_default=text("false"))
    intro: Mapped[str | None] = mapped_column(String(64))
    deadline_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16))
    member_count: Mapped[int] = mapped_column(server_default="0")
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    cancelled_by: Mapped[str | None] = mapped_column(String(8))
    arrived_table_session_id: Mapped[uuid.UUID | None]
    status_at: Mapped[datetime]
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class PartyMember(Base):
    """拼团成员。退出只改状态（LEFT），可以再次加入（新的一行）。"""

    __tablename__ = "party_member"
    __table_args__ = (
        CheckConstraint(_in("status", (JOINED, LEFT)), name="status"),
        Index(
            "uq_party_member_joined",
            "party_id",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'JOINED'"),
        ),
        Index("ix_party_member_user", "user_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    party_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.party.id"))
    user_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(8))
    joined_at: Mapped[datetime]
    left_at: Mapped[datetime | None]


# ---------- 等位（S12a） ----------

WL_WAITING = "WAITING"
WL_CALLED = "CALLED"
WL_SEATED = "SEATED"
WL_EXPIRED = "EXPIRED"
WL_CANCELLED = "CANCELLED"
WL_STATUSES = (WL_WAITING, WL_CALLED, WL_SEATED, WL_EXPIRED, WL_CANCELLED)
WL_ACTIVE = (WL_WAITING, WL_CALLED)
# 结束原因（S12a spec §3）
WL_END_REASONS = ("TIMEOUT", "SKIPPED", "DAY_END", "USER", "STAFF", "USER_DELETED", "SEATED")


class WaitlistTicket(Base):
    """等位号。号码按门店 + 营业日从 1 递增；店员代取的号不关联顾客（user_id 为空）。"""

    __tablename__ = "waitlist_ticket"
    __table_args__ = (
        CheckConstraint(_in("status", WL_STATUSES), name="status"),
        CheckConstraint(
            f"end_reason IS NULL OR {_in('end_reason', WL_END_REASONS)}", name="end_reason"
        ),
        CheckConstraint("party_size >= 1", name="party_size_positive"),
        CheckConstraint("number >= 1", name="number_positive"),
        UniqueConstraint("store_id", "business_day", "number", name="uq_waitlist_ticket_number"),
        Index(
            "uq_waitlist_ticket_active_user",
            "user_id",
            unique=True,
            postgresql_where=text(_in("status", WL_ACTIVE)),
        ),
        Index("ix_waitlist_ticket_day", "store_id", "business_day", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    business_day: Mapped[date]
    number: Mapped[int]
    user_id: Mapped[uuid.UUID | None]
    party_size: Mapped[int]
    note: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    called_at: Mapped[datetime | None]
    call_deadline_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID | None]  # 店员代取时的员工 ID
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")
