"""算分的请求和响应（S35）。"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.rul.schemas import RuleArtOut
from app.rul.score import EndRule, Item, ScoreInput, ScoreResult, Tie

SheetStatus = Literal["DRAFT", "PUBLISHED", "REVIEW", "DISABLED", "RETIRED"]
# 只能选颜色，不能输入名字，免得留下个人资料
PlayerColor = Literal["红", "蓝", "绿", "黄", "黑", "白", "紫", "橙", "灰", "棕", "粉"]


class SheetCite(BaseModel):
    code: str
    label: str
    title: str
    text: str


class SheetOut(BaseModel):
    id: uuid.UUID
    edition_id: uuid.UUID
    seat_id: uuid.UUID | None  # 这局记在哪次到店上（当时的玩家编号）；店员速算为空
    name: str
    mode: Literal["ONCE", "ROUNDS"]
    win: Literal["HIGH", "LOW"]
    items: list[Item]
    ties: list[Tie]
    tie_note: str
    end: EndRule | None
    scope: str
    counts: list[int]  # 可以选的人数
    players: int | None  # 本桌正在计时的人数，不在可选范围内时为空
    expansions: list[str]  # 本桌登记的扩展：这张表没有算
    cites: list[SheetCite]
    art: list[RuleArtOut]  # 计分项和符号用到的图标
    photo: bool  # 能不能拍照识别（预留，现在都是否）


class ScoreMate(BaseModel):
    column: Annotated[int, Field(strict=True, ge=1, le=19)]  # 第一列是自己
    user_id: uuid.UUID


class ScoreMatchIn(BaseModel):
    input: ScoreInput
    labels: Annotated[list[PlayerColor | None], Field(max_length=20)]
    mates: Annotated[list[ScoreMate], Field(max_length=19)] = Field(default_factory=list)
    early: bool = False  # 还没达到结束条件，玩家确认提前结束
    seat_id: uuid.UUID | None = None  # 哪次到店玩的（§4.4）；不给就是现在


class ScorePhotoIn(BaseModel):
    data_url: Annotated[str, StringConstraints(max_length=4_000_000)]


class ScorePhotoOut(BaseModel):
    """识别出的一位玩家的数量，只用来预先填好，由玩家核对。"""

    cells: dict[str, Any]
    unsure: list[str]


class SheetCaseRow(BaseModel):
    name: str
    totals: list[int]
    winners: list[int]


class SheetRow(BaseModel):
    """后台的一行：内容、试算题和还不能发布的原因。"""

    id: uuid.UUID
    edition_id: uuid.UUID
    name: str
    version_no: int
    status: SheetStatus
    items: list[Item]
    tie_note: str
    scope: str
    cases: list[SheetCaseRow]
    problems: list[str]  # 不为空就不能发布
    changed: list[str]  # 上次发布后内容改过的规则条目，提醒店长核对；核对后可以发布
    created_at: datetime
    published_at: datetime | None


__all__ = ["ScoreInput", "ScoreResult"]
