"""OPS 的请求与响应结构（S8a spec §6）。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.auth import Reason

TicketType = Literal[
    "CALL", "CHECKOUT_HELP", "ORDER", "TEACH", "RULES", "CLEAN", "RESHELVE", "REPAIR", "OTHER"
]
CustomerTicketType = Literal["CALL", "TEACH", "RULES", "CLEAN"]
TicketStatus = Literal["OPEN", "IN_PROGRESS", "DONE", "CANCELLED"]
ExceptionType = Literal[
    "DEBT",
    "BAD_DEBT",
    "OVERTIME_SEAT",
    "PAYMENT_MISMATCH",
    "PAID_ON_VOID",
    "RENTAL_OVERDUE",
    "DEVICE_OFFLINE",  # IoT I0
    "REFUND_FAILED",  # S28e
]
ExceptionStatus = Literal["OPEN", "RESOLVED", "DISMISSED"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
ChurnReason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]

DEFAULT_CHURN_REASONS = (
    "价格偏高",
    "环境或座位",
    "桌游不够",
    "等待太久",
    "服务",
    "距离交通",
    "其他",
)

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
    # S8b 流失原因选项（店员登记时选一项）
    churn_reasons: Annotated[list[ChurnReason], Field(min_length=1, max_length=20)] = Field(
        default_factory=lambda: list(DEFAULT_CHURN_REASONS)
    )
    # S23：登记后多少分钟内本人可删除；0 = 不能删除
    registration_delete_minutes: Annotated[int, Field(ge=0, le=120)] = 10
    # S23 收尾：工作记录（员工工作量）最长日期范围（天）
    work_report_max_days: Annotated[int, Field(ge=1, le=92)] = 31


class CustomerTicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: CustomerTicketType
    note: Note | None = None  # 只有请店员教学时能带：哪款桌游、学到哪一步（S31）

    @model_validator(mode="after")
    def _check(self) -> CustomerTicketIn:
        if self.note and self.type != "TEACH":
            raise ValueError("只有教学能带备注")
        return self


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
    teach_title_id: uuid.UUID | None = None
    teach_players: int | None = None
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


class CompleteIn(BaseModel):
    """S8b：教学、规则讲解工单完成时可以记桌游和人数（都可空）。"""

    model_config = ConfigDict(extra="forbid")

    title_id: uuid.UUID | None = None
    players: Annotated[int, Field(ge=1, le=50)] | None = None


# ---------- S8b 检查清单 ----------

ChecklistKind = Literal["OPEN", "CLOSE", "DAILY"]
ItemText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ChecklistItemIn(BaseModel):
    key: Annotated[str, StringConstraints(max_length=40)] | None = None  # 空 = 新条目
    text: ItemText


class ChecklistTemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    kind: ChecklistKind
    items: Annotated[list[ChecklistItemIn], Field(min_length=1, max_length=50)]
    active: bool = True
    sort: Annotated[int, Field(ge=0, le=999)] = 0


class ChecklistItem(BaseModel):
    key: str
    text: str


class ChecklistTemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: ChecklistKind
    items: list[ChecklistItem]
    active: bool
    sort: int
    updated_at: datetime


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: bool
    note: Note | None = None


class ChecklistItemState(BaseModel):
    key: str
    text: str
    done: bool
    note: str | None
    staff_name: str | None
    updated_at: datetime | None


class ChecklistToday(BaseModel):
    template_id: uuid.UUID
    name: str
    kind: ChecklistKind
    business_day: date
    started: bool  # 今天已有勾选（条目文字是快照）
    done_count: int
    items: list[ChecklistItemState]


# ---------- S8b 交接班 ----------


class HandoverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class HandoverTicket(BaseModel):
    id: uuid.UUID
    type: TicketType
    status: TicketStatus
    table_code: str | None
    assignee_name: str | None


class HandoverException(BaseModel):
    id: uuid.UUID
    type: ExceptionType
    table_code: str | None
    amount_fen: int | None


class HandoverChecklistGap(BaseModel):
    template_name: str
    text: str


class HandoverSummary(BaseModel):
    tickets: list[HandoverTicket]
    exceptions: list[HandoverException]
    checklist: list[HandoverChecklistGap]


class HandoverOut(BaseModel):
    id: uuid.UUID
    status: Literal["PENDING", "ACKNOWLEDGED", "CANCELLED"]
    from_staff_id: uuid.UUID
    from_name: str
    to_staff_id: uuid.UUID | None
    to_name: str | None
    note: str | None
    summary: HandoverSummary
    created_at: datetime
    closed_at: datetime | None
    mine: bool  # 我是交班人


# ---------- S8b 登记 ----------

UnmetKind = Literal["TABLE_FULL", "GAME_UNAVAILABLE", "OTHER"]


class UnmetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: UnmetKind
    party_size: Annotated[int, Field(ge=1, le=50)] | None = None
    title_id: uuid.UUID | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _check(self) -> UnmetIn:
        if self.kind == "TABLE_FULL" and not self.party_size:
            raise ValueError("满桌被拒要填人数")
        if self.kind == "GAME_UNAVAILABLE" and not self.title_id:
            raise ValueError("要选想玩的桌游")
        if self.kind == "OTHER" and not self.note:
            raise ValueError("其他类要写备注")
        return self


class ChurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ChurnReason
    note: Note | None = None


class RegistrationIn(BaseModel):
    """kind = UNMET 时填 unmet；CHURN 时填 churn。"""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["UNMET", "CHURN"]
    unmet: UnmetIn | None = None
    churn: ChurnIn | None = None

    @model_validator(mode="after")
    def _check(self) -> RegistrationIn:
        if (self.kind == "UNMET") != (self.unmet is not None) or (self.kind == "CHURN") != (
            self.churn is not None
        ):
            raise ValueError("登记内容与类型不符")
        return self


class RegistrationOut(BaseModel):
    id: uuid.UUID
    kind: Literal["UNMET", "CHURN"]
    sub_kind: str  # UNMET：TABLE_FULL / GAME_UNAVAILABLE / OTHER；CHURN：原因
    source: Literal["USER", "STAFF"]
    business_day: date
    party_size: int | None
    title_id: uuid.UUID | None
    title_name: str | None
    note: str | None
    staff_name: str | None
    created_at: datetime
    deletable: bool  # 自己登记且在可删除窗口内
    delete_minutes: int  # 当前可删除窗口（分钟，来自 ops.settings；0 = 不能删除）


class CountRow(BaseModel):
    key: str
    label: str
    count: int


class RegistrationSummary(BaseModel):
    rows: list[RegistrationOut]
    unmet_by_kind: list[CountRow]
    unmet_by_title: list[CountRow]
    churn_by_reason: list[CountRow]
    table_full_people: int  # 满桌被拒的人数合计


class WantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_id: uuid.UUID


class WantOut(BaseModel):
    existing: bool


# ---------- S8b 工作记录 ----------


class WorkRow(BaseModel):
    staff_id: uuid.UUID
    staff_name: str
    tickets_done: int
    done_by_type: dict[str, int]
    avg_handle_minutes: int | None
    teach_count: int
    teach_players: int
    teach_minutes: int
    teach_titles: list[CountRow]
    checklist_items: int
    handovers_given: int
    handovers_taken: int


class WorkReport(BaseModel):
    start: date
    end: date
    rows: list[WorkRow]
