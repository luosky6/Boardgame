"""OPS 的请求与响应结构（S8a spec §6）。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.auth import Reason

TicketType = Literal[
    "CALL", "CHECKOUT_HELP", "ORDER", "TEACH", "RULES", "CLEAN", "RESHELVE", "REPAIR", "OTHER"
]
CustomerTicketType = Literal["CALL", "TEACH", "RULES", "CLEAN"]
TicketStatus = Literal["OPEN", "IN_PROGRESS", "DONE", "CANCELLED"]
ExceptionType = Literal["DEBT", "BAD_DEBT", "OVERTIME_SEAT", "PAYMENT_MISMATCH", "PAID_ON_VOID"]
ExceptionStatus = Literal["OPEN", "RESOLVED", "DISMISSED"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]

DEFAULT_PRIORITY: dict[str, int] = {
    "CALL": 1,
    "CHECKOUT_HELP": 1,
    "ORDER": 2,
    "TEACH": 3,
    "RULES": 3,
    "CLEAN": 4,
    "RESHELVE": 5,
    "REPAIR": 5,
    "OTHER": 5,
}


class OpsSettings(BaseModel):
    """配置 ops.settings（S8a spec §7）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    # 类型 → 优先级（1 最先）；缺的类型按 5
    ticket_priority: dict[TicketType, Annotated[int, Field(ge=1, le=9)]] = Field(
        default_factory=lambda: dict(DEFAULT_PRIORITY)  # type: ignore[arg-type]
    )
    # 计时超过 N 小时也打开"超时未结账"异常；0 = 只在打烊时检查
    overtime_hours: Annotated[int, Field(ge=0, le=48)] = 0


class CustomerTicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: CustomerTicketType


class StaffTicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: TicketType
    table_id: uuid.UUID | None = None
    copy_id: uuid.UUID | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _check(self) -> StaffTicketIn:
        if self.type == "RESHELVE":
            raise ValueError("归位工单由系统生成")
        return self


class AssignIn(BaseModel):
    staff_id: uuid.UUID


class ReasonIn(BaseModel):
    reason: Reason


class OptionalReasonIn(BaseModel):
    reason: Reason | None = None


class ServiceTicketOut(BaseModel):
    id: uuid.UUID
    type: TicketType
    status: TicketStatus
    source: Literal["USER", "STAFF", "EVENT"]
    priority: int
    table_id: uuid.UUID | None
    table_code: str | None
    copy_id: uuid.UUID | None
    copy_label: str | None  # 库存编号 + 作品名
    note: str | None
    assignee_staff_id: uuid.UUID | None
    assignee_name: str | None
    mine: bool  # 当前店员是负责人
    created_at: datetime
    claimed_at: datetime | None
    done_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    version: int


class MyTicketOut(BaseModel):
    """顾客看到的自己发起的工单（不含负责人信息）。"""

    id: uuid.UUID
    type: CustomerTicketType
    status: TicketStatus
    table_code: str | None
    created_at: datetime


class CustomerTicketResult(BaseModel):
    ticket: MyTicketOut
    existing: bool  # 同桌同类已有未完成的工单


class ExceptionOut(BaseModel):
    id: uuid.UUID
    type: ExceptionType
    status: ExceptionStatus
    ref_type: str
    ref_id: uuid.UUID
    table_id: uuid.UUID | None
    table_code: str | None
    amount_fen: int | None
    detail: dict[str, object]
    opened_at: datetime
    closed_at: datetime | None
    close_reason: str | None
    closed_by_name: str | None
