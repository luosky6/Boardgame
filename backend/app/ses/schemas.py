"""SES 的请求与响应模型（core-flow v2：玩家、访客编号、可选绑定）。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.auth import Reason
from app.ses.models import NOTE_MAX
from app.txn import service as txn
from app.txn.service import OrderOut

# 扫码得到的原文（会员码 bg:id:...、桌位令牌），由后端解析
CodeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTE_MAX)]
SeatStatus = Literal["ACTIVE", "QUOTED", "CLOSED", "CLOSED_WITH_DEBT", "WRITTEN_OFF", "REMOVED"]
BoundBy = Literal["STAFF", "USER"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 请求 ----------


REGISTER_MAX = 100  # 一次入桌登记最多人数


class RegisterIn(BaseModel):
    """入桌登记：生成 count 个玩家，从现在开始计时；空闲桌同时锁桌。

    identity_codes 依次绑定到新玩家（可选，个数不超过 count）。
    """

    # 上限不小于预约、拼团人数配置的上限（rsv.settings ≤ 100），关联后不会被截断
    count: int = Field(ge=1, le=REGISTER_MAX)
    identity_codes: list[CodeText] = Field(default_factory=list, max_length=REGISTER_MAX)
    reservation_id: uuid.UUID | None = None  # 关联今天待到店的预约（S7a）
    party_id: uuid.UUID | None = None  # 关联今天已成团的拼团（S7b）；与 reservation_id 二选一
    confirm_held: bool = False  # 桌位已被别的预约预留时，确认仍要登记

    @model_validator(mode="after")
    def _one_link(self) -> RegisterIn:
        if self.reservation_id and self.party_id:
            raise ValueError("一次登记只能关联一条预约或一个拼团")
        return self


class BindIn(BaseModel):
    """店员扫顾客会员码绑定一个未绑定的玩家。"""

    identity_code: CodeText


class CustomerBindIn(BaseModel):
    """顾客扫桌位码后按访客编号选一个玩家绑定（"就是我"）。"""

    seat_id: uuid.UUID


class UnbindIn(BaseModel):
    reason: Reason


class SwapIn(BaseModel):
    """调换同一桌位会话里两个计费中玩家的绑定。"""

    seat_a: uuid.UUID
    seat_b: uuid.UUID
    reason: Reason


class NoteIn(BaseModel):
    note: Note = ""  # 空串 = 清除


class RemoveIn(BaseModel):
    seat_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    reason: Reason


class CorrectStartIn(BaseModel):
    seat_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    started_at: datetime
    reason: Reason


class MoveIn(BaseModel):
    seat_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    target_table_id: uuid.UUID


class EndOverride(BaseModel):
    """个别玩家的实际离开时间（不早于开始、不晚于此刻），必须填原因。"""

    seat_id: uuid.UUID
    ended_at: datetime
    reason: Reason


class CheckoutIn(BaseModel):
    """发起结账：可跨桌选多个计时中的玩家（R15）。"""

    seat_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    end_overrides: list[EndOverride] = Field(default_factory=list, max_length=50)
    # 付款人的动态会员码：只在"会员价按付款人算"（PAYER）时使用（S5b spec §4.5）
    payer_text: str | None = Field(default=None, max_length=256)


class CloseSeatsIn(BaseModel):
    """代结账转欠款 / 登记坏账：按实际离开时间（不填 = 此刻）计费，必须填原因。"""

    seat_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    ended_at: datetime | None = None
    reason: Reason


# ---------- 响应 ----------


class SeatOut(_Out):
    """玩家（店员视图）。"""

    id: uuid.UUID
    table_session_id: uuid.UUID
    seq_no: int
    label: str
    note: str | None
    status: SeatStatus
    started_at: datetime
    billing_end_at: datetime | None
    user_id: uuid.UUID | None
    bound_at: datetime | None
    bound_by: BoundBy | None
    closed_at: datetime | None
    close_type: str | None
    nickname: str | None = None  # 已绑定用户的昵称
    user_code: str | None = None  # 已绑定用户的编号


class SeatEventOut(_Out):
    seat_id: uuid.UUID
    type: str
    actor_type: str
    payload: dict[str, object]
    occurred_at: datetime


class SessionOut(BaseModel):
    """桌位会话（店员视图）。"""

    id: uuid.UUID
    table_id: uuid.UUID
    table_code: str
    capacity: int
    status: Literal["OPEN", "RELEASED"]
    locked_at: datetime
    released_at: datetime | None
    release_reason: str | None
    seats: list[SeatOut]
    active_count: int
    over_capacity: bool
    timeline: list[SeatEventOut] = Field(default_factory=list)
    server_time: datetime


class VisitorOut(BaseModel):
    """C-05 的访客列表：只有编号和开始时间，没有任何身份信息。"""

    seat_id: uuid.UUID
    label: str
    started_at: datetime


class MySeatOut(BaseModel):
    """顾客自己的计时（C-06 / C-01）。不含同桌其他人（R31）。"""

    seat_id: uuid.UUID
    label: str
    table_id: uuid.UUID
    table_code: str
    started_at: datetime
    status: Literal["ACTIVE", "QUOTED"] = "ACTIVE"
    server_time: datetime


class TableEntryOut(BaseModel):
    """C-05 桌位页：公开信息；登录后再带自己的玩家和本桌访客列表。"""

    table_id: uuid.UUID
    table_code: str
    table_name: str | None
    table_type_name: str
    capacity: int
    service_status: str
    occupied: bool
    logged_in: bool
    my_seat: MySeatOut | None = None
    visitors: list[VisitorOut] = Field(default_factory=list)
    server_time: datetime


class BoardSeat(BaseModel):
    id: uuid.UUID
    label: str
    status: Literal["ACTIVE", "QUOTED"]
    checkout_id: uuid.UUID | None = None  # 结账中的玩家所在的结账单
    note: str | None
    nickname: str | None
    bound: bool
    started_at: datetime


class BoardHeld(BaseModel):
    """空闲桌上生效的预约预留（S7a）。"""

    reservation_id: uuid.UUID
    start_at: datetime
    party_size: int


class BoardTable(BaseModel):
    """可视化桌况的一张桌卡。"""

    table_id: uuid.UUID
    code: str
    short_code: str
    name: str | None
    zone: str | None
    capacity: int
    table_type_id: uuid.UUID
    service_status: str
    version: int
    session_id: uuid.UUID | None
    locked_at: datetime | None
    seats: list[BoardSeat]
    over_capacity: bool
    held: BoardHeld | None = None  # 空闲且在预留窗口内时显示"已预定"


class BoardOut(BaseModel):
    tables: list[BoardTable]
    server_time: datetime


class MoveOut(BaseModel):
    target: SessionOut
    released_session_ids: list[uuid.UUID]


class CheckoutSeatOut(BaseModel):
    seat_id: uuid.UUID
    label: str
    table_code: str
    status: SeatStatus
    started_at: datetime
    billing_end_at: datetime | None
    end_override_at: datetime | None
    end_reason: str | None


class CheckoutOut(BaseModel):
    """结账单 + 当前订单（S-07）。"""

    id: uuid.UUID
    status: Literal["OPEN", "CANCELLED", "COMPLETED"]
    requested_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    payer_user_id: uuid.UUID | None
    seats: list[CheckoutSeatOut]
    order: OrderOut
    server_time: datetime


class CheckoutBrief(BaseModel):
    id: uuid.UUID
    status: str
    requested_at: datetime
    labels: list[str]
    order_code: str
    total_fen: int
    paid_fen: int
    expired: bool


# ---------- 点单（S5c） ----------


class ProductOrderIn(BaseModel):
    """点单。店员代点必须带 seat_id；顾客不带（用自己计费中的玩家）。"""

    items: Annotated[list[txn.CartItem], Field(min_length=1, max_length=20)]
    seat_id: uuid.UUID | None = None
