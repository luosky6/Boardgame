"""SES 营业会话模块的表（schema: ses）。字段说明见 docs/architecture/erd.md §3。"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "ses"

# 桌位会话（state-machines §3）
OPEN = "OPEN"
RELEASED = "RELEASED"
ALL_CLOSED = "ALL_CLOSED"
MOVED_OUT = "MOVED_OUT"

# 席位 = 座位（state-machines §2；QUOTED / CLOSED / CLOSED_WITH_DEBT 在 S5 加入）
EMPTY = "EMPTY"  # 空座：已锁定、无人入座、不计时
ACTIVE = "ACTIVE"  # 已入桌、计时中
REMOVED = "REMOVED"
SEAT_STATUSES = (EMPTY, ACTIVE, REMOVED)
# 计费中的状态：S5 加 QUOTED，同时重建 uq_seat_user_billing
BILLING_STATUSES = (ACTIVE,)

LOCK = "LOCK"
ADDED = "ADDED"
JOIN = "JOIN"
ORIGINS = (LOCK, ADDED, JOIN)

# 移除的座位类型
CLOSE_REMOVED = "REMOVED"

# 席位时间线
EV_ADDED = "ADDED"
EV_CLAIMED = "CLAIMED"
EV_UNCLAIMED = "UNCLAIMED"
EV_REMOVED = "REMOVED"
EV_MOVED_IN = "MOVED_IN"
EV_MOVED_OUT = "MOVED_OUT"
EV_START_CORRECTED = "START_CORRECTED"
EV_PAYER_CHANGED = "PAYER_CHANGED"
SEAT_EVENT_TYPES = (
    EV_ADDED,
    EV_CLAIMED,
    EV_UNCLAIMED,
    EV_REMOVED,
    EV_MOVED_IN,
    EV_MOVED_OUT,
    EV_START_CORRECTED,
    EV_PAYER_CHANGED,
)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class TableSession(Base):
    """桌位会话：一次锁桌到释放。一张桌最多一个 OPEN 会话（AC-01）。"""

    __tablename__ = "table_session"
    __table_args__ = (
        CheckConstraint(_in("status", (OPEN, RELEASED)), name="status"),
        CheckConstraint(
            f"(status = '{OPEN}' AND released_at IS NULL AND release_reason IS NULL)"
            f" OR (status = '{RELEASED}' AND released_at IS NOT NULL"
            f" AND {_in('release_reason', (ALL_CLOSED, MOVED_OUT))})",
            name="released",
        ),
        CheckConstraint("initial_seat_count >= 1", name="initial_seat_count"),
        Index(
            "uq_table_session_open_table",
            "table_id",
            unique=True,
            postgresql_where=text(f"status = '{OPEN}'"),
        ),
        Index("ix_table_session_locked_at", "locked_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID]  # STR 的桌位，只存 ID
    status: Mapped[str] = mapped_column(String(16), server_default=OPEN)
    locked_at: Mapped[datetime]
    locked_by: Mapped[uuid.UUID]  # 店员 staff_id
    initial_seat_count: Mapped[int]
    payer_user_id: Mapped[uuid.UUID | None]
    released_at: Mapped[datetime | None]
    release_reason: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(server_default="1")


class Seat(Base):
    """席位 = 桌上的座位，一个人的计时单位。

    空座（EMPTY）不计时；已入桌（ACTIVE）从 started_at 计时。user_id 为空的已入桌座位是同行人，
    挂在 payer_user_id 名下；已绑定用户的座位 payer_user_id 是本人。
    """

    __tablename__ = "seat"
    __table_args__ = (
        CheckConstraint(_in("status", SEAT_STATUSES), name="status"),
        CheckConstraint(_in("origin", ORIGINS), name="origin"),
        CheckConstraint("seq_no >= 1", name="seq_no"),
        CheckConstraint("(user_id IS NULL) = (claimed_at IS NULL)", name="claimed"),
        CheckConstraint(
            f"(status = '{EMPTY}') = (origin IS NULL)"
            f" AND (status = '{EMPTY}') = (started_at IS NULL)"
            f" AND (status <> '{EMPTY}' OR user_id IS NULL)",
            name="empty",
        ),
        # 未移除的座位号不重复
        Index(
            "uq_seat_session_seq",
            "table_session_id",
            "seq_no",
            unique=True,
            postgresql_where=text(f"status <> '{REMOVED}'"),
        ),
        # 一个用户最多一个计费中的席位（R5）
        Index(
            "uq_seat_user_billing",
            "user_id",
            unique=True,
            postgresql_where=text(f"{_in('status', BILLING_STATUSES)} AND user_id IS NOT NULL"),
        ),
        Index("ix_seat_session_status", "table_session_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    table_session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.table_session.id"))
    seq_no: Mapped[int]
    origin: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24), server_default=EMPTY)
    user_id: Mapped[uuid.UUID | None]
    claimed_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    payer_user_id: Mapped[uuid.UUID | None]
    billing_end_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    close_type: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(server_default="1")


class SeatEvent(Base):
    """席位时间线（只追加）：认领、解除认领、移除、移动、修正开始时间、改付款人。"""

    __tablename__ = "seat_event"
    __table_args__ = (
        CheckConstraint(_in("type", SEAT_EVENT_TYPES), name="type"),
        Index("ix_seat_event_seat", "seat_id", "occurred_at"),
        Index("ix_seat_event_session", "table_session_id", "occurred_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    seat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.seat.id"))
    table_session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.table_session.id"))
    type: Mapped[str] = mapped_column(String(24))
    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None]
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime]
