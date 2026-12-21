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


# 编号要和 packages/design-tokens/src/accents.ts 一致（tests/str/test_accent.py 核对）
Accent = Literal["indigo", "blue", "cyan", "violet", "magenta", "graphite"]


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
    accent: Accent
    logo_version: int = 0
    logo_mime: str | None = Field(default=None, exclude=True)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def logo_url(self) -> str | None:
        """店铺 logo 地址（公开）；没上传时为空，前端显示默认占位标。v 参数随更换变化，便于缓存。"""
        return f"/api/v1/str/store/logo?v={self.logo_version}" if self.logo_mime else None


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
LAYOUT_MAX_FLOORS = 5

FloorCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{1,8}$")]


class LayoutFloorIn(BaseModel):
    """一层楼（S14b）：编号如 1F、2F，名称如"一楼"。"""

    code: FloorCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=16)] | None = None


class LayoutFloorOut(LayoutFloorIn):
    model_config = ConfigDict(from_attributes=True)


def _default_floors() -> list[LayoutFloorIn]:
    return [LayoutFloorIn(code="1F", name="一楼")]


class LayoutElementIn(BaseModel):
    kind: Literal[
        "TABLE", "SHELF", "WALL", "DOOR", "LABEL", "ROOM", "STAIRS", "PLANT", "DESK", "WINDOW"
    ]
    ref_id: uuid.UUID | None = None
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=16)] | None = None
    x: Annotated[int, Field(ge=0, lt=LAYOUT_COLS)]
    y: Annotated[int, Field(ge=0, lt=LAYOUT_ROWS)]
    w: Annotated[int, Field(ge=1, le=LAYOUT_COLS)]
    h: Annotated[int, Field(ge=1, le=LAYOUT_ROWS)]
    floor: FloorCode = "1F"
    shape: Literal["RECT", "ROUND"] | None = None
    rotation: Annotated[int, Field(ge=0, lt=360)] = 0


class LayoutElementOut(LayoutElementIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class LayoutIn(BaseModel):
    version: int
    floors: Annotated[list[LayoutFloorIn], Field(min_length=1, max_length=LAYOUT_MAX_FLOORS)] = (
        Field(default_factory=_default_floors)
    )
    elements: Annotated[list[LayoutElementIn], Field(max_length=LAYOUT_MAX_ELEMENTS)]


class LayoutOut(BaseModel):
    """门店地图（任何人可读：只有几何、桌位与货架 ID 和文字，不含人）。"""

    cols: int = LAYOUT_COLS
    rows: int = LAYOUT_ROWS
    version: int
    floors: list[LayoutFloorOut]
    elements: list[LayoutElementOut]


LOGO_MIMES = ("image/png", "image/jpeg", "image/webp")
LOGO_MAX_BYTES = 300 * 1024


class StoreAccentIn(BaseModel):
    accent: Accent


class StoreLogoIn(BaseModel):
    """店铺 logo：data URL（data:image/png;base64,...）。

    前端先缩到 ≤512px；只收 PNG / JPEG / WebP。
    """

    data_url: Annotated[str, StringConstraints(max_length=LOGO_MAX_BYTES * 4 // 3 + 64)]
