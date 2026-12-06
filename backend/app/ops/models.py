"""OPS 运营模块的表（schema: ops）。字段说明见 docs/architecture/erd.md §8。

只保存用户 / 员工 ID；备注、原因不写个人资料（硬性规则 9）。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "ops"


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


# ---------- 工单（state-machines §9） ----------

OPEN = "OPEN"
IN_PROGRESS = "IN_PROGRESS"
DONE = "DONE"
CANCELLED = "CANCELLED"
TICKET_STATUSES = (OPEN, IN_PROGRESS, DONE, CANCELLED)
TICKET_ACTIVE = (OPEN, IN_PROGRESS)

TICKET_TYPES = (
    "CALL",
    "CHECKOUT_HELP",
    "ORDER",
    "TEACH",
    "RULES",
    "CLEAN",
    "RESHELVE",
    "REPAIR",
    "OTHER",
)
CUSTOMER_TYPES = ("CALL", "TEACH", "RULES", "CLEAN")
RESHELVE = "RESHELVE"

SRC_USER = "USER"
SRC_STAFF = "STAFF"
SRC_EVENT = "EVENT"

_ACTIVE_SQL = _in("status", TICKET_ACTIVE)


class ServiceTicket(Base):
    __tablename__ = "service_ticket"
    __table_args__ = (
        CheckConstraint(_in("status", TICKET_STATUSES), name="status"),
        CheckConstraint(_in("type", TICKET_TYPES), name="type"),
        CheckConstraint(_in("source", (SRC_USER, SRC_STAFF, SRC_EVENT)), name="source"),
        # 顾客呼叫：同一桌同一类型未完成的只有一条（operations-rules §1）
        Index(
            "uq_ticket_user_table_type",
            "table_id",
            "type",
            unique=True,
            postgresql_where=text(f"source = 'USER' AND {_ACTIVE_SQL}"),
        ),
        # 归位：同一库存未完成的只有一条
        Index(
            "uq_ticket_reshelve_copy",
            "copy_id",
            unique=True,
            postgresql_where=text(f"type = 'RESHELVE' AND {_ACTIVE_SQL}"),
        ),
        Index("ix_ticket_store_status", "store_id", "status", "created_at"),
        Index("ix_ticket_assignee", "assignee_staff_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(8))
    table_id: Mapped[uuid.UUID | None]
    table_session_id: Mapped[uuid.UUID | None]
    copy_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(100))
    requested_by_user_id: Mapped[uuid.UUID | None]
    created_by_staff_id: Mapped[uuid.UUID | None]
    assignee_staff_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    claimed_at: Mapped[datetime | None]
    done_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    status_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


# ---------- 异常（state-machines §10） ----------

EXC_OPEN = "OPEN"
RESOLVED = "RESOLVED"
DISMISSED = "DISMISSED"
EXC_STATUSES = (EXC_OPEN, RESOLVED, DISMISSED)
EXC_TYPES = ("DEBT", "BAD_DEBT", "OVERTIME_SEAT", "PAYMENT_MISMATCH", "PAID_ON_VOID")


class ExceptionCase(Base):
    __tablename__ = "exception_case"
    __table_args__ = (
        CheckConstraint(_in("status", EXC_STATUSES), name="status"),
        CheckConstraint(_in("type", EXC_TYPES), name="type"),
        Index(
            "uq_exception_open_ref",
            "type",
            "ref_type",
            "ref_id",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
        Index("ix_exception_store_status", "store_id", "status", "opened_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    ref_type: Mapped[str] = mapped_column(String(16))  # ORDER / TABLE_SESSION / PAYMENT
    ref_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID | None]
    amount_fen: Mapped[int | None]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    close_reason: Mapped[str | None] = mapped_column(String(200))
    closed_by_staff_id: Mapped[uuid.UUID | None]
