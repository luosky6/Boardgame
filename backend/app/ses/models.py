"""SES 营业会话模块的表（schema: ses）。字段说明见 docs/architecture/erd.md §3。"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "ses"

# 桌位会话（state-machines §3）
OPEN = "OPEN"
RELEASED = "RELEASED"
ALL_CLOSED = "ALL_CLOSED"
MOVED_OUT = "MOVED_OUT"

# 玩家（state-machines §2）
ACTIVE = "ACTIVE"  # 计时中
QUOTED = "QUOTED"  # 在结账单里，已报价待支付
CLOSED = "CLOSED"  # 已结账
CLOSED_WITH_DEBT = "CLOSED_WITH_DEBT"  # 代结账转欠款
WRITTEN_OFF = "WRITTEN_OFF"  # 登记坏账
REMOVED = "REMOVED"  # 登记错，移除，不收费
SEAT_STATUSES = (ACTIVE, QUOTED, CLOSED, CLOSED_WITH_DEBT, WRITTEN_OFF, REMOVED)
# 计费中的状态：仍占用桌位、仍算"一人一个计费中玩家"（R5）
BILLING_STATUSES = (ACTIVE, QUOTED)

# close_type
CLOSE_REMOVED = "REMOVED"  # 登记错移除，不收费
CLOSE_PAID = "PAID"
CLOSE_DEBT = "DEBT"
CLOSE_WRITTEN_OFF = "WRITTEN_OFF"
CLOSE_TYPES = (CLOSE_REMOVED, CLOSE_PAID, CLOSE_DEBT, CLOSE_WRITTEN_OFF)

# 结账单（state-machines §5）
CHECKOUT_OPEN = "OPEN"
CHECKOUT_CANCELLED = "CANCELLED"
CHECKOUT_COMPLETED = "COMPLETED"

# 绑定方式
BY_STAFF = "STAFF"
BY_USER = "USER"

NOTE_MAX = 20

# 玩家时间线
EV_ADDED = "ADDED"
EV_BOUND = "BOUND"
EV_UNBOUND = "UNBOUND"
EV_NOTE_CHANGED = "NOTE_CHANGED"
EV_REMOVED = "REMOVED"
EV_MOVED_IN = "MOVED_IN"
EV_MOVED_OUT = "MOVED_OUT"
EV_START_CORRECTED = "START_CORRECTED"
EV_QUOTED = "QUOTED"  # 被选进结账单
EV_QUOTE_CANCELLED = "QUOTE_CANCELLED"  # 取消结账，继续计时
EV_CLOSED = "CLOSED"  # 结账 / 代结账 / 坏账
SEAT_EVENT_TYPES = (
    EV_ADDED,
    EV_BOUND,
    EV_UNBOUND,
    EV_NOTE_CHANGED,
    EV_REMOVED,
    EV_MOVED_IN,
    EV_MOVED_OUT,
    EV_START_CORRECTED,
    EV_QUOTED,
    EV_QUOTE_CANCELLED,
    EV_CLOSED,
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
    released_at: Mapped[datetime | None]
    release_reason: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(server_default="1")


class Seat(Base):
    """玩家：桌上的一个人，计时和计费的最小单位（core-flow v2）。

    只由店员入桌登记产生，从 started_at 计时。user_id 为空 = 访客；绑定只记录"是谁"，不影响计时。
    label 是访客编号（初始桌位简称 + 当天流水号），换桌不变。
    """

    __tablename__ = "seat"
    __table_args__ = (
        CheckConstraint(_in("status", SEAT_STATUSES), name="status"),
        CheckConstraint("seq_no >= 1", name="seq_no"),
        CheckConstraint("(user_id IS NULL) = (bound_at IS NULL)", name="bound"),
        CheckConstraint(_in("bound_by", (BY_STAFF, BY_USER)), name="bound_by"),
        CheckConstraint("(user_id IS NULL) = (bound_by IS NULL)", name="bound_by_set"),
        CheckConstraint(f"char_length(note) <= {NOTE_MAX}", name="note_len"),
        CheckConstraint(_in("close_type", CLOSE_TYPES), name="close_type"),
        UniqueConstraint("table_session_id", "seq_no", name="uq_seat_session_seq"),
        UniqueConstraint("store_id", "business_day", "label", name="uq_seat_label"),
        # 一个用户最多绑定一个计费中的玩家（R5）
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
    seq_no: Mapped[int]  # 本会话内的登记顺序
    business_day: Mapped[date]
    label: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(NOTE_MAX))
    status: Mapped[str] = mapped_column(String(24), server_default=ACTIVE)
    started_at: Mapped[datetime]
    added_by: Mapped[uuid.UUID]  # 登记的店员 staff_id
    user_id: Mapped[uuid.UUID | None]
    bound_at: Mapped[datetime | None]
    bound_by: Mapped[str | None] = mapped_column(String(8))
    billing_end_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    close_type: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(server_default="1")


class SeatEvent(Base):
    """玩家时间线（只追加）：登记、绑定、解除绑定、备注、移除、移动、修正开始时间。"""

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


class Checkout(Base):
    """结账单：店员选中的若干玩家（可跨桌，R15）+ 当前报价订单（TXN）。"""

    __tablename__ = "checkout"
    __table_args__ = (
        CheckConstraint(
            _in("status", (CHECKOUT_OPEN, CHECKOUT_CANCELLED, CHECKOUT_COMPLETED)), name="status"
        ),
        Index("ix_checkout_status", "store_id", "status"),
        Index("ix_checkout_order", "order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16), server_default=CHECKOUT_OPEN)
    initiated_by: Mapped[uuid.UUID]  # staff_id
    order_id: Mapped[uuid.UUID]  # 当前订单（TXN），重新报价后换成新订单
    payer_user_id: Mapped[uuid.UUID | None]  # 会员价按付款人算时扫的付款人（S5b）
    requested_at: Mapped[datetime]
    completed_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(server_default="1")


class CheckoutSeat(Base):
    """结账单里的玩家。一个玩家同一时间只能在一张未完成的结账单里（R32）。"""

    __tablename__ = "checkout_seat"
    __table_args__ = (
        Index(
            "uq_checkout_seat_active",
            "seat_id",
            unique=True,
            postgresql_where=text("active"),
        ),
        Index("ix_checkout_seat_checkout", "checkout_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    checkout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.checkout.id"))
    seat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.seat.id"))
    end_override_at: Mapped[datetime | None]  # 店员填的实际离开时间
    end_reason: Mapped[str | None] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
