"""GAM 对外的数据结构（接口和公开 service 共用）。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
CodeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

TitleKind = Literal["BASE", "EXPANSION"]
TermKind = Literal["MECHANIC", "STAFF_TAG"]
RelationKind = Literal["REQUIRES", "COMPATIBLE_WITH", "LANGUAGE_VARIANT_OF"]
CopyStatus = Literal["ON_SHELF", "INSPECTION", "MAINTENANCE", "RETIRED"]
TagKind = Literal["NFC", "QR", "UHF"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 词表 ----------


class TermOut(_Out):
    id: uuid.UUID
    kind: TermKind
    name: str
    sort: int
    active: bool


class TermIn(BaseModel):
    kind: TermKind
    name: ShortText
    sort: int = 0


class TermUpdate(BaseModel):
    name: ShortText
    sort: int = 0
    active: bool = True


# ---------- 作品 ----------


class TutorialLink(BaseModel):
    title: ShortText
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class _TitleFields(BaseModel):
    name: Name
    aliases: list[Name] = Field(default_factory=list, max_length=10)
    difficulty: int = Field(ge=1, le=5)
    min_players: int = Field(ge=1, le=99)
    max_players: int = Field(ge=1, le=99)
    duration_min: int = Field(gt=0, le=1440)
    cover_url: Annotated[str, StringConstraints(max_length=500)] | None = None
    rules_summary: Annotated[str, StringConstraints(max_length=2000)] | None = None
    tutorial_links: list[TutorialLink] = Field(default_factory=list, max_length=10)
    listed: bool = True
    term_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _players(self) -> _TitleFields:
        if self.min_players > self.max_players:
            raise ValueError("人数下限不能大于上限")
        return self


class TitleIn(_TitleFields):
    kind: TitleKind = "BASE"
    base_title_id: uuid.UUID | None = None
    code: CodeText | None = None  # 不填由系统分配


class TitleUpdate(_TitleFields):
    version: int


class TitleRef(_Out):
    id: uuid.UUID
    code: str
    name: str


class TitleBrief(_Out):
    id: uuid.UUID
    code: str
    kind: TitleKind
    base_title_id: uuid.UUID | None
    name: str
    difficulty: int
    min_players: int
    max_players: int
    duration_min: int
    cover_url: str | None
    listed: bool
    mechanics: list[str] = []
    staff_tags: list[str] = []
    available_count: int = 0  # 在架盒数


class EditionOut(_Out):
    id: uuid.UUID
    title_id: uuid.UUID
    code: str
    name: str
    language: str
    publisher: str | None
    version: int


class RelationOut(BaseModel):
    id: uuid.UUID
    from_edition_id: uuid.UUID
    from_code: str
    to_edition_id: uuid.UUID
    to_code: str
    kind: RelationKind


class TitleDetail(TitleBrief):
    aliases: list[str]
    rules_summary: str | None
    tutorial_links: list[TutorialLink]
    term_ids: list[uuid.UUID]
    version: int
    base: TitleRef | None
    expansions: list[TitleRef]
    editions: list[EditionOut]
    relations: list[RelationOut]


# ---------- 版本与关系 ----------


class EditionIn(BaseModel):
    title_id: uuid.UUID
    name: Name
    language: ShortText
    publisher: Name | None = None
    code: CodeText | None = None


class EditionUpdate(BaseModel):
    name: Name
    language: ShortText
    publisher: Name | None = None
    version: int


class RelationIn(BaseModel):
    from_edition_id: uuid.UUID
    to_edition_id: uuid.UUID
    kind: RelationKind


# ---------- 库存 ----------


class CopyIn(BaseModel):
    edition_id: uuid.UUID
    count: int = Field(default=1, ge=1, le=50)
    code: CodeText | None = None  # 只在 count=1 时可以指定
    home_shelf_zone_id: uuid.UUID | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _code_single(self) -> CopyIn:
        if self.code and self.count != 1:
            raise ValueError("一次入库多盒时不能指定编号")
        return self


class CopyUpdate(BaseModel):
    home_shelf_zone_id: uuid.UUID | None = None
    note: Note | None = None
    version: int


class CopyStatusIn(BaseModel):
    status: CopyStatus
    reason: Note | None = None  # 退役必填
    version: int


class CopyOut(BaseModel):
    id: uuid.UUID
    code: str
    status: CopyStatus
    edition_id: uuid.UUID
    edition_code: str
    edition_name: str
    language: str
    title_id: uuid.UUID
    title_code: str
    title_name: str
    home_shelf_zone_id: uuid.UUID | None
    home_shelf_code: str | None
    note: str | None
    version: int


class TagOut(_Out):
    id: uuid.UUID
    kind: TagKind
    status: Literal["ACTIVE", "REVOKED"]
    bound_at: datetime
    revoked_at: datetime | None
    epc: str | None = None  # 只有 UHF 有；NFC / QR 的令牌不可还原


class LocationOut(_Out):
    location_type: str
    location_id: uuid.UUID
    location_code: str | None = None
    from_at: datetime
    to_at: datetime | None


class CopyDetail(CopyOut):
    tags: list[TagOut]
    locations: list[LocationOut]


class CopyPublic(BaseModel):
    """盒子标签解析结果（任何人可见，不含操作人和位置历史）。"""

    id: uuid.UUID
    code: str
    status: CopyStatus
    title_id: uuid.UUID
    title_name: str
    edition_name: str
    language: str


class AssetTagIssueIn(BaseModel):
    kind: TagKind
    epc: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None

    @model_validator(mode="after")
    def _epc(self) -> AssetTagIssueIn:
        if self.kind == "UHF" and not self.epc:
            raise ValueError("UHF 标签需要填写 EPC")
        if self.kind != "UHF" and self.epc:
            raise ValueError("只有 UHF 标签填写 EPC")
        return self


class AssetTagIssued(BaseModel):
    """NFC / QR 的明文链接只在发放时返回一次。"""

    tag_id: uuid.UUID
    asset_id: uuid.UUID
    kind: TagKind
    token: str | None = None
    url: str | None = None
    epc: str | None = None


# ---------- 批量导入 ----------


class ImportIn(BaseModel):
    file_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    content: Annotated[str, StringConstraints(max_length=2_000_000)]


class ImportIssue(BaseModel):
    line: int  # CSV 文件中的行号（表头为第 1 行）
    message: str


class ImportReport(BaseModel):
    rows: int
    new_titles: int
    new_editions: int
    new_copies: int
    matched_copies: int
    errors: list[ImportIssue]
    warnings: list[ImportIssue]


class ImportResult(ImportReport):
    batch_id: uuid.UUID
