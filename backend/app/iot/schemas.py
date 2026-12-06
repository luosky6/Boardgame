"""IOT 接口的请求与响应模型（I0 spec §9）。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{2,16}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
ZoneKind = Literal["TABLE", "SHELF", "OTHER"]
TagStateName = Literal["UNKNOWN", "CANDIDATE", "CONFIRMED", "MISSING", "UNCERTAIN"]
SuggestionStatus = Literal["OPEN", "ACCEPTED", "DISMISSED", "EXPIRED"]


# ---------- 设置（plt 配置 iot.settings，全部是占位默认值，open-questions 120 起） ----------


class IotSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    window_seconds: Annotated[int, Field(ge=2, le=300)] = 10
    min_reads: Annotated[int, Field(ge=1, le=100)] = 3
    rssi_margin: Annotated[int, Field(ge=0, le=40)] = 6
    confirm_seconds: Annotated[int, Field(ge=0, le=600)] = 20
    missing_seconds: Annotated[int, Field(ge=10, le=3600)] = 60
    binding_mode: Literal["OFF", "SHADOW"] = "SHADOW"
    suggestion_ttl_minutes: Annotated[int, Field(ge=1, le=240)] = 30
    offline_seconds: Annotated[int, Field(ge=30, le=3600)] = 120
    retention_days: Annotated[int, Field(ge=1, le=365)] = 30


# ---------- 档案 ----------


class DeviceIn(BaseModel):
    code: Code
    name: Name


class DeviceUpdate(BaseModel):
    name: Name
    active: bool
    version: int


class PortIn(BaseModel):
    port: Annotated[int, Field(strict=True, ge=1, le=16)]
    zone_id: uuid.UUID


class PortsIn(BaseModel):
    ports: list[PortIn] = Field(max_length=16)
    version: int


class PortOut(BaseModel):
    port: int
    zone_id: uuid.UUID
    zone_code: str


class DeviceOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    active: bool
    online: bool  # 停用的为 false
    last_heartbeat_at: datetime | None
    last_seen_at: datetime | None
    ports: list[PortOut]
    created_at: datetime
    version: int


class DeviceKeyOut(BaseModel):
    """新建或重置密钥时返回一次，之后无法再查看。"""

    device: DeviceOut
    key: str


class ZoneIn(BaseModel):
    code: Code
    name: Name
    kind: ZoneKind
    table_id: uuid.UUID | None = None
    shelf_zone_id: uuid.UUID | None = None


class ZoneUpdate(BaseModel):
    name: Name
    table_id: uuid.UUID | None = None
    shelf_zone_id: uuid.UUID | None = None
    version: int


class ZoneOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: ZoneKind
    table_id: uuid.UUID | None
    table_code: str | None
    shelf_zone_id: uuid.UUID | None
    version: int


# ---------- 上报 ----------


class ObservationIn(BaseModel):
    port: Annotated[int, Field(strict=True, ge=1, le=16)]
    epc: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=64)]
    rssi: Annotated[int, Field(strict=True, ge=-100, le=0)]
    read_at: datetime


class IngestIn(BaseModel):
    batch_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    sent_at: datetime | None = None
    observations: list[ObservationIn] = Field(max_length=500)


class IngestOut(BaseModel):
    accepted: int
    dropped_port: int  # 端口没有配置
    dropped_clock: int  # 读到时刻太晚或太早
    unknown_tags: int  # 没有登记的 EPC（已入库，不推断）
    replay: bool  # 重复的批次：返回第一次的结果


# ---------- 推断与建议 ----------


class Evidence(BaseModel):
    zone_id: uuid.UUID
    zone_code: str
    reads: int
    avg_rssi: float


class TagStateOut(BaseModel):
    epc: str
    copy_id: uuid.UUID
    copy_code: str
    title_name: str
    state: TagStateName
    state_since: datetime
    zone_code: str | None  # CONFIRMED 的区域，否则候选区域
    last_seen_at: datetime | None
    evidence: list[Evidence]


class SuggestionOut(BaseModel):
    id: uuid.UUID
    copy_id: uuid.UUID
    copy_code: str
    title_name: str
    table_id: uuid.UUID
    table_code: str
    zone_code: str
    status: SuggestionStatus
    evidence: list[Evidence]
    created_at: datetime
    closed_at: datetime | None
    close_reason: str | None
    misread: bool


class DismissIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    misread: bool = False


class ShadowStats(BaseModel):
    suggested: int
    accepted: int
    dismissed: int
    misread: int
    expired: int
    open: int
    accept_rate: float | None  # 登记 ÷（登记 + 忽略）
