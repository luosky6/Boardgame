"""SES 的请求与响应模型。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# 扫码得到的原文（身份码 bg:id:...、桌位令牌），由后端解析
CodeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
SeatOrigin = Literal["LOCK", "ADDED", "JOIN"]
SeatStatus = Literal["EMPTY", "ACTIVE", "REMOVED"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LockIn(BaseModel):
    """锁桌：按桌位容量生成座位，其中 `seated_count` 个设为已入桌（从锁桌时计时）。

    `allow_over_capacity` 表示店员已对超出容量做了二次确认。
    """

    table_id: uuid.UUID
    seated_count: int = Field(ge=1, le=99)
    payer_identity_code: CodeText | None = None
    allow_over_capacity: bool = False


class JoinIn(BaseModel):
    """顾客入桌：选一个座位绑定。必须带扫码得到的桌位令牌（防止只凭桌位 ID 远程入桌）。"""

    table_token: CodeText
    seat_id: uuid.UUID


class JoinOnBehalfIn(BaseModel):
    seat_id: uuid.UUID
    identity_code: CodeText


class SeatOut(_Out):
    id: uuid.UUID
    seq_no: int
    origin: SeatOrigin | None
    status: SeatStatus
    user_id: uuid.UUID | None
    claimed_at: datetime | None
    started_at: datetime | None
    payer_user_id: uuid.UUID | None
    closed_at: datetime | None
    close_type: str | None


class SessionOut(_Out):
    """桌位会话（店员视图）。"""

    id: uuid.UUID
    table_id: uuid.UUID
    status: Literal["OPEN", "RELEASED"]
    locked_at: datetime
    initial_seat_count: int
    payer_user_id: uuid.UUID | None
    released_at: datetime | None
    release_reason: str | None
    seats: list[SeatOut]
    server_time: datetime


class JoinOut(BaseModel):
    """入桌结果：只含本人的席位。"""

    table_session_id: uuid.UUID
    table_id: uuid.UUID
    seat: SeatOut
    is_payer: bool
    server_time: datetime
