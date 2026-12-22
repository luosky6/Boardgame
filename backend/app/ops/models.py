"""OPS 运营模块的表（schema: ops）。字段说明见 docs/architecture/erd.md §8。

只保存用户 / 员工 ID；备注、原因不写个人资料（硬性规则 9）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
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
    # S8b 教学类工单完成时记录（不收费，只记工作量）
    teach_title_id: Mapped[uuid.UUID | None]
    teach_players: Mapped[int | None]


# ---------- 异常（state-machines §10） ----------

EXC_OPEN = "OPEN"
RESOLVED = "RESOLVED"
DISMISSED = "DISMISSED"
EXC_STATUSES = (EXC_OPEN, RESOLVED, DISMISSED)
EXC_TYPES = (
    "DEBT",
    "BAD_DEBT",
    "OVERTIME_SEAT",
    "PAYMENT_MISMATCH",
    "PAID_ON_VOID",
    "RENTAL_OVERDUE",  # S12b
    "DEVICE_OFFLINE",  # IoT I0
    "REFUND_FAILED",  # S28e
)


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
    ref_type: Mapped[str] = mapped_column(String(16))  # ORDER / TABLE_SESSION / PAYMENT / RENTAL
    ref_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID | None]
    amount_fen: Mapped[int | None]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    close_reason: Mapped[str | None] = mapped_column(String(200))
    closed_by_staff_id: Mapped[uuid.UUID | None]


# ---------- 检查清单（S8b，operations-rules §3） ----------

CHECKLIST_KINDS = ("OPEN", "CLOSE", "DAILY")


class ChecklistTemplate(Base):
    __tablename__ = "checklist_template"
    __table_args__ = (
        CheckConstraint(_in("kind", CHECKLIST_KINDS), name="kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(8))
    # [{"key": str, "text": str}]，有序
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    sort: Mapped[int] = mapped_column(server_default="0")
    updated_at: Mapped[datetime]


class ChecklistRun(Base):
    """某模板某营业日的执行；第一次勾选时创建并快照条目文字。"""

    __tablename__ = "checklist_run"
    __table_args__ = (
        UniqueConstraint("template_id", "business_day", name="uq_checklist_run_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    template_id: Mapped[uuid.UUID]
    business_day: Mapped[date]
    name: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(8))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime]


class ChecklistRunItem(Base):
    __tablename__ = "checklist_run_item"
    __table_args__ = (
        UniqueConstraint("run_id", "item_key", name="uq_checklist_run_item"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID]
    item_key: Mapped[str] = mapped_column(String(40))
    done: Mapped[bool]
    note: Mapped[str | None] = mapped_column(String(100))
    staff_id: Mapped[uuid.UUID]
    updated_at: Mapped[datetime]


# ---------- 交接班（S8b） ----------

HO_PENDING = "PENDING"
HO_ACKNOWLEDGED = "ACKNOWLEDGED"
HO_CANCELLED = "CANCELLED"
HO_STATUSES = (HO_PENDING, HO_ACKNOWLEDGED, HO_CANCELLED)


class ShiftHandover(Base):
    __tablename__ = "shift_handover"
    __table_args__ = (
        CheckConstraint(_in("status", HO_STATUSES), name="status"),
        # 全店同时只有一条待接班
        Index(
            "uq_handover_pending",
            "store_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index("ix_handover_store_created", "store_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16))
    from_staff_id: Mapped[uuid.UUID]
    to_staff_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]


# ---------- 登记（S8b，operations-rules §4） ----------

UNMET_KINDS = ("TABLE_FULL", "GAME_UNAVAILABLE", "OTHER")


class UnmetDemand(Base):
    __tablename__ = "unmet_demand"
    __table_args__ = (
        CheckConstraint(_in("kind", UNMET_KINDS), name="kind"),
        CheckConstraint(_in("source", (SRC_USER, SRC_STAFF)), name="source"),
        # 顾客"想玩"：同人同作品同营业日一条
        Index(
            "uq_unmet_user_title_day",
            "user_id",
            "title_id",
            "business_day",
            unique=True,
            postgresql_where=text("source = 'USER'"),
        ),
        Index("ix_unmet_store_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(8))
    business_day: Mapped[date]
    party_size: Mapped[int | None]
    title_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(100))
    staff_id: Mapped[uuid.UUID | None]
    user_id: Mapped[uuid.UUID | None]  # 只用于去重，不对外显示
    created_at: Mapped[datetime]


class ChurnRecord(Base):
    """流失原因：只由店员登记，不关联顾客。"""

    __tablename__ = "churn_record"
    __table_args__ = (
        Index("ix_churn_store_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    business_day: Mapped[date]
    reason: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(100))
    staff_id: Mapped[uuid.UUID]
    created_at: Mapped[datetime]
