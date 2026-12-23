"""文字处理：归一化、数字、个人信息。都是纯函数。"""

import hashlib
import re
import unicodedata

_ICON = re.compile(r"\[图标:([^\]]*)\]")
_PUNCT = re.compile(r"[\W_]+")
# 复用旧回答时只忽略空格和句读；不动小数点、加减号，"3.5" 和 "35" 不能算同一个问题
_SPACE_AND_STOPS = re.compile(r"[\s，。？！、,?!~…；;：:]+")

_PII = (
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)"),
    re.compile(r"(?<!\d)\d{7,}(?!\d)"),  # 其他长数字：卡号、QQ 号等，规则里用不到
)

_CN = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
_NUM = re.compile(r"\d+|[零〇一二两三四五六七八九十百]+")


def plain(text: str) -> str:
    """去掉图标标记，统一全半角。"""
    return unicodedata.normalize("NFKC", _ICON.sub(r"\1", text))


def squash(text: str) -> str:
    """只留文字和数字，用于逐字核对引文。"""
    return _PUNCT.sub("", plain(text)).lower()


def _layout(text: str) -> tuple[str, list[str], list[int]]:
    """给人看的原文，和用于核对的字符及其在原文里的位置。

    图标标记换成「文字」；前面刚写过同样的字（"X标记[图标:X标记]"）就不再重复显示，
    但仍留在核对用的字符里，因为模型看到的资料里有它。
    """
    shown, flat, origin = "", [], []
    for i, part in enumerate(_ICON.split(text)):
        icon = i % 2 == 1
        repeated = icon and shown.endswith(part)
        for ch in part if repeated or not icon else f"「{part}」":
            if not repeated:
                shown += ch
            for c in squash(ch):
                flat.append(c)
                origin.append(len(shown) - 1)
    return shown, flat, origin


def display(text: str) -> str:
    """给人看的原文，除图标标记外一字不改。"""
    return _layout(text)[0]


def mark(text: str, quotes: list[str]) -> list[tuple[str, bool]]:
    """把原文切成段，引文所在的地方标出来。引文和原文只差空格、标点、全半角（核对时已保证）。"""
    shown, flat, origin = _layout(text)
    joined = "".join(flat)
    on = [False] * len(shown)
    for q in quotes:
        key = squash(q)
        at = joined.find(key) if key else -1
        if at >= 0:
            a, b = origin[at], origin[at + len(key) - 1]
            on[a : b + 1] = [True] * (b + 1 - a)
    out: list[tuple[str, bool]] = []
    start = 0
    for i in range(1, len(shown) + 1):
        if i == len(shown) or on[i] != on[start]:
            out.append((shown[start:i], on[start]))
            start = i
    return out


_HAN = re.compile(r"[\u4e00-\u9fff]")
_KANA = re.compile(r"[\u3041-\u30ff]")


def chinese(text: str) -> bool:
    """规则书是不是中文：汉字够多，且不是夹着大量假名的日文。"""
    han = len(_HAN.findall(text))
    return han * 5 > sum(c.isalnum() for c in text) and len(_KANA.findall(text)) * 5 < han


def question_hash(question: str) -> str:
    text = _SPACE_AND_STOPS.sub("", unicodedata.normalize("NFKC", question)).lower()
    return hashlib.sha256(text.encode()).hexdigest()


def redact(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for pattern in _PII:
        text = pattern.sub("[已隐去]", text)
    return text


def _cn_number(s: str) -> int | None:
    if len(s) > 1:
        s = s.replace("零", "").replace("〇", "")  # "三百零五"里的零只是占位
    total, current = 0, None
    for ch in s:
        if ch in _CN:
            if current is not None:
                return None  # "二三"这类不是一个数
            current = _CN[ch]
        else:
            unit = 100 if ch == "百" else 10
            total += (1 if current is None else current) * unit
            current = None
    return total + (current or 0)


def numbers(text: str) -> set[int]:
    """文字里的数字，阿拉伯数字和中文数字统一。1 不算：中文里"一个""一次"太常见。"""
    out: set[int] = set()
    for token in _NUM.findall(plain(text)):
        if token.isdigit():
            out.add(int(token))
        elif (n := _cn_number(token)) is not None:
            out.add(n)
        else:
            out |= {_CN[c] for c in token if c in _CN}
    return out - {1}
