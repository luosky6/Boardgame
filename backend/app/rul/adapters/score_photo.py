"""拍照识别算分（S35 预留，还没有实现）。

以后接上识别时，在这里实现 ScorePhotoReader，并让 score_photo_reader() 返回它：
- 只返回一位玩家每一项的数量，由玩家核对后再计算；总分仍由 app/rul/score.py 的公式算。
- 照片不保存，不进日志。
没有实现时，算分页不显示"拍照识别"。
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.rul.score import Sheet


@dataclass(frozen=True)
class PhotoReading:
    cells: dict[str, Any]  # 计分项编号 → 数量；认不出的不返回
    unsure: list[str] = field(default_factory=list)  # 没把握、要玩家重点核对的项


class ScorePhotoReader(Protocol):
    async def read(self, image: bytes, mime: str, sheet: Sheet) -> PhotoReading: ...


def score_photo_reader() -> ScorePhotoReader | None:
    return None
