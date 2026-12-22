"""回答里的数字核对（S27d spec §7）：回答只能引用工具返回的数字。

逐个在本轮的工具结果里找；金额允许分转元，比率允许去掉正负号。
日期、时间、小于 10 的整数不查（太常见，查了全是误报）。找不到的交给界面标出来。
"""

import re
from decimal import Decimal, InvalidOperation

_NUM = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?")
_SKIP = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-15
    r"|\d{4}-\d{1,2}(?!\d)"  # 2026-11（月份）
    r"|\d{4}年\d{1,2}月(?:\d{1,2}日)?"
    r"|\d{1,2}月\d{1,2}[日号]?"
    r"|\d{1,2}-\d{1,2}(?!\d)"  # 12-15
    r"|\d{1,2}/\d{1,2}(?!\d)"
    r"|\d{1,2}:\d{2}"
    r"|\d{4}年"
    r"|(?:周|星期)[一二三四五六日天]"
)


def _value(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None


def _known(results: list[str]) -> set[Decimal]:
    out: set[Decimal] = set()
    for text in results:
        for m in _NUM.finditer(text):
            v = _value(m.group())
            if v is None:
                continue
            out.add(v.normalize())
            if v == v.to_integral_value():
                out.add((v / 100).normalize())  # 分 → 元
    return out


def _matches(v: Decimal, known: set[Decimal]) -> bool:
    if v.normalize() in known:
        return True
    places = -v.as_tuple().exponent if v.as_tuple().exponent < 0 else 0  # type: ignore[operator]
    q = Decimal(1).scaleb(-places)
    return any(k.quantize(q) == v for k in known if abs(k - v) < 1)


def unverified(answer: str, results: list[str]) -> list[str]:
    """回答里在工具结果中找不到的数字（原样文字，去重，最多 10 个）。"""
    if not results:
        return []
    known = _known(results)
    text = _SKIP.sub(" ", answer)
    out: list[str] = []
    for m in _NUM.finditer(text):
        raw = m.group()
        v = _value(raw)
        if v is None or (v == v.to_integral_value() and v < 10):
            continue
        if not _matches(v, known) and raw not in out:
            out.append(raw)
    return out[:10]
