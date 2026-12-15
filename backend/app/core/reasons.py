"""带说明码的原因文字（S22）。

检查钩子、提示条等历史上直接返回中文句子。`Reason` 是 `str` 的子类：值仍是中文原文
（调用方、测试按字符串用都不变），同时带 `code` + `params`，前端按码翻译，
没有码的旧数据回退翻译原文。
参数里的业务数据（作品名、规则名等）原样放入，枚举用代码。
"""

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field


class Reason(str):
    code: str
    params: dict[str, Any]

    def __new__(cls, text: str, code: str, **params: Any) -> Reason:
        obj = super().__new__(cls, text)
        obj.code = code
        obj.params = params
        return obj


class ReasonItem(BaseModel):
    """与同一个列表里的原文按下标一一对应；没有码时 code 为空。"""

    code: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


def reason_item(text: str) -> ReasonItem:
    if isinstance(text, Reason):
        return ReasonItem(code=text.code, params=dict(text.params))
    return ReasonItem()


def reason_items(texts: Sequence[str]) -> list[ReasonItem]:
    return [reason_item(x) for x in texts]
