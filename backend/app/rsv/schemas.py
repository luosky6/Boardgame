"""RSV 的请求与响应结构（S7a spec §5）。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.auth import Reason

Status = Literal["PENDING", "CONFIRMED", "CANCELLED", "ARRIVED", "NO_SHOW"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]
WishIds = Annotated[list[uuid.UUID], Field(max_length=5)]


class RsvSettings(BaseModel):
    """预约设置（plt 配置 key = rsv.settings，S7a spec §4.6）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    max_days_ahead: Annotated[int, Field(ge=0, le=90)] = 14
    min_minutes: Annotated[int, Field(ge=15, le=1440)] = 60
    max_minutes: Annotated[int, Field(ge=15, le=1440)] = 480
    default_minutes: Annotated[int, Field(ge=15, le=1440)] = 180
    max_party_size: Annotated[int, Field(ge=1, le=100)] = 20
    max_active_per_user: Annotated[int, Field(ge=1, le=20)] = 3
    hold_before_minutes: Annotated[int, Field(ge=0, le=720)] = 60
    no_show_minutes: Annotated[int, Field(ge=5, le=720)] = 30
    deposit_fen: Annotated[int, Field(ge=0, le=1_000_000)] = 0
    deposit_refund_hours: Annotated[int, Field(ge=0, le=168)] = 2

    @model_validator(mode="after")
    def _check(self) -> RsvSettings:
        if not self.min_minutes <= self.default_minutes <= self.max_minutes:
            raise ValueError("默认时长要在最短和最长时长之间")
        return self


class ReservationIn(BaseModel):
    """顾客创建预约。"""

    model_config = ConfigDict(extra="forbid")

    start_at: datetime
    minutes: Annotated[int, Field(ge=1, le=1440)]
    party_size: Annotated[int, Field(ge=1, le=100)]
    wish_title_ids: WishIds = []


class StaffReservationIn(ReservationIn):
    """店员代建：可指定桌位、关联顾客（扫身份码）、写简短备注。"""

    held_table_id: uuid.UUID | None = None
    identity_code: Annotated[str, StringConstraints(max_length=200)] | None = None
    note: Note | None = None


class ReservationUpdate(BaseModel):
    """修改。不传的字段不变；held_table_id、note 只有店员能改（传 clear_table 取消指定桌位）。"""

    model_config = ConfigDict(extra="forbid")

    version: int
    start_at: datetime | None = None
    minutes: Annotated[int, Field(ge=1, le=1440)] | None = None
    party_size: Annotated[int, Field(ge=1, le=100)] | None = None
    wish_title_ids: WishIds | None = None
    held_table_id: uuid.UUID | None = None
    clear_table: bool = False
    note: Note | None = None


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason | None = None  # 店员取消必填


class TitleRef(BaseModel):
    id: uuid.UUID
    name: str


class ReservationOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    user_code: str | None  # 会员编号（店员看）
    user_nickname: str | None
    start_at: datetime
    end_at: datetime
    minutes: int
    party_size: int
    wish_titles: list[TitleRef]
    held_table_id: uuid.UUID | None
    held_table_code: str | None
    note: str | None
    status: Status
    deposit_fen: int
    deposit_order_id: uuid.UUID | None
    deposit_pay_code: str | None  # 待付押金时去 C-07 支付
    deposit_status: str | None  # 押金订单：QUOTED / PAID / VOIDED
    deposit_refunded_fen: int
    deposit_forfeited: bool
    cancel_reason: str | None
    cancelled_by: str | None
    by_staff: bool  # 店员代建
    status_at: datetime
    created_at: datetime
    version: int


class HeldReservation(BaseModel):
    """桌位上生效的预留（SES 桌况、入桌登记用）。"""

    reservation_id: uuid.UUID
    table_id: uuid.UUID
    start_at: datetime
    party_size: int
