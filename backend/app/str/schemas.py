"""STR 对外的数据结构（接口和公开 service 共用）。"""

import uuid
from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.core.auth import Reason
from app.str.domain import WeeklyHours, short_code

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
ShortName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8, pattern=r"^[^\s-]+$")
]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StoreOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    timezone: str
    address: str | None
    contact_phone: str | None
    business_hours: WeeklyHours
    business_day_cutoff: time
    quote_hold_minutes: int
    version: int


class StoreUpdate(BaseModel):
    name: ShortText
    address: Annotated[str, StringConstraints(max_length=200)] | None = None
    contact_phone: Annotated[str, StringConstraints(max_length=32)] | None = None
    business_hours: WeeklyHours
    business_day_cutoff: time
    quote_hold_minutes: Annotated[int, Field(ge=1, le=120)] = 10
    version: int


class TableTypeOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    sort: int


class TableTypeIn(BaseModel):
    code: Code
    name: ShortText
    sort: int = 0


class TableOut(_Out):
    id: uuid.UUID
    code: str
    name: str | None
    short_name: str | None
    capacity: int
    zone: str | None
    table_type_id: uuid.UUID
    service_status: Literal["IN_SERVICE", "MAINTENANCE"]
    version: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def short_code(self) -> str:
        """访客编号前缀：简称，没有简称时为去掉前导零的编号。"""
        return short_code(self.code, self.short_name)


class TableIn(BaseModel):
    code: Code
    name: ShortText | None = None
    short_name: ShortName | None = None  # 简称（≤8，不含空格和"-"）
    capacity: int = Field(gt=0, le=99)
    zone: ShortText | None = None
    table_type_id: uuid.UUID


class TableUpdate(TableIn):
    version: int


class TableServiceIn(BaseModel):
    service_status: Literal["IN_SERVICE", "MAINTENANCE"]
    reason: Reason
    version: int


class ShelfOut(_Out):
    id: uuid.UUID
    code: str
    name: str | None
    parent_id: uuid.UUID | None


class ShelfIn(BaseModel):
    code: Code
    name: ShortText | None = None
    parent_id: uuid.UUID | None = None


class TagIssueIn(BaseModel):
    kind: Literal["QR", "NFC"]


class TagIssued(BaseModel):
    """明文令牌只在发放时返回一次，用于打印二维码或写入 NFC。"""

    table_id: uuid.UUID
    kind: str
    token: str
    url: str


class TablePublic(BaseModel):
    """桌位公开信息（任何人可见，不含人）。"""

    id: uuid.UUID
    code: str
    name: str | None
    table_type_name: str
    capacity: int
    service_status: str


LAYOUT_COLS = 40
LAYOUT_ROWS = 24
LAYOUT_MAX_ELEMENTS = 200


class LayoutElementIn(BaseModel):
    kind: Literal["TABLE", "SHELF", "WALL", "DOOR", "LABEL"]
    ref_id: uuid.UUID | None = None
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=16)] | None = None
    x: Annotated[int, Field(ge=0, lt=LAYOUT_COLS)]
    y: Annotated[int, Field(ge=0, lt=LAYOUT_ROWS)]
    w: Annotated[int, Field(ge=1, le=LAYOUT_COLS)]
    h: Annotated[int, Field(ge=1, le=LAYOUT_ROWS)]


class LayoutElementOut(LayoutElementIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class LayoutIn(BaseModel):
    version: int
    elements: Annotated[list[LayoutElementIn], Field(max_length=LAYOUT_MAX_ELEMENTS)]


class LayoutOut(BaseModel):
    """门店地图（任何人可读：只有几何、桌位与货架 ID 和文字，不含人）。"""

    cols: int = LAYOUT_COLS
    rows: int = LAYOUT_ROWS
    version: int
    elements: list[LayoutElementOut]
