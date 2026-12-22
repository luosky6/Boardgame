"""基础查询的意图识别（S26）：固定的关键词和数字规则，不调用模型。中、英、日各一套。

在桌顾客的话大多是规则问题，所以 strict=True 时只认明确指向门店的说法，
其余都交给规则问答（"这张牌多少钱"不能当成问桌费）。
"""

import re
from dataclasses import dataclass

from app.rul.schemas import Level, Topic

PLAYERS_MAX = 20
MINUTES_MAX = 1440

_NUM: dict[str, float] = {"一": 1, "二": 2, "两": 2, "俩": 2, "三": 3, "仨": 3, "四": 4, "五": 5}
_NUM |= {"六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 0.5, "an": 1, "a": 1}
_NUM |= {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "half an": 0.5}
_N = r"(\d{1,3}(?:\.5)?|[一二两俩三仨四五六七八九十])"


def _any(*words: str) -> re.Pattern[str]:
    return re.compile("|".join(words), re.IGNORECASE)


# 明确指向门店的说法：在桌、不在桌都认
_STRICT: dict[Topic, re.Pattern[str]] = {
    "TABLES": _any(
        "空桌", r"\b(free|empty|available) tables?\b", "空いている?(テーブル|席)", "空席"
    ),
    "PRICES": _any(
        "收费",
        "桌费",
        "(一|每)个?小时多少钱",
        r"\btable fees?\b",
        r"\bhourly rate\b",
        r"\bper hour\b",
        "席料",
        "利用料金",
    ),
    "HOURS": _any(
        "营业",
        "打烊",
        "几点(关门|开门|下班)",
        r"\bopening hours\b",
        r"\bwhat time do you (close|open)\b",
        "営業",
        "閉店",
        "開店",
    ),
    "GAMES": _any(
        "[选挑]一?[款个]?(桌游|游戏)",
        "推荐.{0,8}(桌游|游戏)",
        "推荐[一几两三]款",
        "换一?款",
        "玩点?(什么|啥)",
        r"\brecommend.{0,12}games?\b",
        r"\bwhat (should|can|to) .{0,6}play\b",
        "おすすめの(ゲーム|ボードゲーム)",
        "何(を|で)遊",
    ),
}
# 不在桌时才认的宽松说法
_LOOSE: dict[Topic, re.Pattern[str]] = {
    "TABLES": _any("空位", "有(没有)?(位置|位子|座位|位|桌)", "满(了|座)", r"\btables?\b", "席"),
    "PRICES": _any(
        "多少钱", "价格", "价钱", "费用", "封顶", r"\bprices?\b", r"\bhow much\b", "料金", "いくら"
    ),
    "HOURS": _any("几点", "开门", "关门", r"\b(open|close)\b", "何時"),
    "GAMES": _any("推荐", "桌游", "适合", r"\brecommend\b", r"\bgames?\b", "おすすめ"),
}
_RULES = _any(
    "规则",
    "怎么(玩|算|用)",
    "能不能",
    "可以.*吗",
    "回合",
    "标记",
    "卡牌",
    "骰子",
    "行动",
    "得分",
    "计分",
    r"\brules?\b",
    r"\bhow (do|to) .{0,12}(play|score|win)\b",
    r"\bturn\b",
    "ルール",
    "ターン",
    "遊び方",
)

_LEVELS: tuple[tuple[Level, re.Pattern[str]], ...] = (
    (
        "BEGINNER",
        _any(
            "新手",
            "新人",
            "入门",
            "简单",
            "轻松",
            "不(要)?太?难",
            r"\bbeginners?\b",
            r"\beasy\b",
            r"\bsimple\b",
            "初心者",
            "簡単",
        ),
    ),
    ("MEDIUM", _any("中等", "适中", r"\bmedium\b", "中級", "ふつう")),
    ("HARD", _any("难", "烧脑", "重策", "硬核", r"\bhard\b", r"\bheavy\b", "難し", "重量級")),
)

_PEOPLE = re.compile(
    rf"(?:{_N}\s*[-~～到至]\s*)?{_N}\s*(?:个人|个|人|位|名|players?\b|people\b|of us\b)",
    re.IGNORECASE,
)
_HOURS_ZH = re.compile(rf"(?:{_N}|(半))\s*个?(半)?\s*(?:小时|钟头|時間)(半)?")
_HOURS_EN = re.compile(
    r"\b(half an|an?|one|two|three|four|five|six|\d{1,2}(?:\.5)?)[\s-]*hours?\b", re.IGNORECASE
)
_MINUTES = re.compile(r"(\d{1,3})[\s-]*(?:分钟|分間?|min(?:ute)?s?\b)", re.IGNORECASE)


@dataclass(frozen=True)
class Intent:
    topic: Topic | None = None
    players: int | None = None
    minutes: int | None = None
    level: Level | None = None
    about_rules: bool = False

    @property
    def filtered(self) -> bool:
        return self.players is not None or self.minutes is not None or self.level is not None


def _value(raw: str) -> float:
    return _NUM[raw.lower()] if raw.lower() in _NUM else float(raw)


def _players(text: str) -> int | None:
    """范围取较多的人数（"4 到 5 个人"按 5 人找，5 人都能玩才合适）。"""
    found = _PEOPLE.search(text)
    if not found:
        return None
    n = int(max(_value(g) for g in found.groups() if g))
    return n if 1 <= n <= PLAYERS_MAX else None


def _minutes(text: str) -> int | None:
    if m := _HOURS_ZH.search(text):
        hours = _value(m[1] or m[2]) + (0.5 if m[3] or m[4] else 0)
    elif m := _HOURS_EN.search(text):
        hours = _value(m[1])
    elif m := _MINUTES.search(text):
        hours = int(m[1]) / 60
    else:
        return None
    n = round(hours * 60)
    return n if 1 <= n <= MINUTES_MAX else None


def parse(text: str, *, strict: bool) -> Intent:
    text = text.strip()
    topic = next((t for t, p in _STRICT.items() if p.search(text)), None)
    if strict and topic is None:
        return Intent(about_rules=True)
    rules = _RULES.search(text) is not None
    players, minutes = _players(text), _minutes(text)
    level = next((lv for lv, p in _LEVELS if p.search(text)), None)
    out = Intent(topic, players, minutes, level, rules)
    if topic is None and not rules:
        loose = next((t for t, p in _LOOSE.items() if p.search(text)), None)
        # 只说了人数、时长这类条件，就是在选桌游
        if loose is None and out.filtered:
            loose = "GAMES"
        return Intent(loose, players, minutes, level, rules)
    return out


def topics_in(text: str) -> set[Topic]:
    """一句话里提到的所有基础查询类别（明确的说法和宽松的说法都算）。

    门店助手用它判断是不是一次问了好几件事（S27a plan §4）。
    """
    found = {t for t, p in _STRICT.items() if p.search(text)}
    found |= {t for t, p in _LOOSE.items() if p.search(text)}
    if _players(text) is not None or _minutes(text) is not None:
        found.add("GAMES")
    return found
