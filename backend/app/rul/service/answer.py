"""提示词和答案检查（plan §4.2、§4.3）。

引文核对只能证明"原文确实有这句话"，不能证明模型理解正确；后者靠发布前测试。
"""

import re
import unicodedata
from dataclasses import dataclass

_TEACH = re.compile(
    r"(从头|完整|整个|全部)(地)?(教|讲|说)|(教|讲)(一下|下)?(我|我们|大家)(怎么)?玩"
    r"|^(这个|这款)?(游戏)?怎么玩$"
    r"|(初次|第一次|新手|入门|规则|完整|全套|整套)的?(教学|教程|讲解)"
    r"|(开始|进入|打开|重新|继续|来个|来一遍)(一下|一遍)?(教学|教程)(模式|吧)?$"
    r"|^(教学|教程)(模式|一下|一遍)?$|(教|学)一遍(规则|游戏|怎么玩)?$"
    r"|^teach(me|us)(howtoplay|toplay|thegame|thisgame)?$|(start|begin|full)(the)?tutorial"
    r"|(最初から|一から)(教えて|説明して)|(チュートリアル|インスト)(を)?(開始|始めて|お願い|して)",
    re.IGNORECASE,
)
# 说的是不要教学
_NO_TEACH = re.compile(r"不用|不要|不想|不需要|别教|别讲|跳过|结束|退出|关闭|停止|取消")


def wants_teaching(question: str) -> bool:
    """明显是要完整教学的，不必调用模型。"""
    text = re.sub(r"[\s，。？！,?!~吧呢啊呀]+", "", question)
    return _TEACH.search(text) is not None and _NO_TEACH.search(text) is None


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str
    cites: tuple[str, ...] = ()  # 引用的编号


@dataclass(frozen=True)
class Cite:
    code: str
    label: str  # 显示用的出处
    quotes: tuple[str, ...]  # 在规则条目里标亮


@dataclass(frozen=True)
class Checked:
    reason: str
    conclusion: str = ""
    answer: str = ""
    details: tuple[tuple[str, str], ...] = ()  # (小标题, 内容)
    cites: tuple[Cite, ...] = ()
    inferred: bool = False


# 说了结论又承认"规则里没写"，不能当成确定的答案
_ADMITS_MISSING = re.compile(r"(规则|资料)(书)?(里|中|上)?(并)?(没有?|未)(明确)?(写|提|说)")


def admits_missing(text: str) -> bool:
    return _ADMITS_MISSING.search(text) is not None


def _cells(line: str) -> list[str]:
    """一行"表头：值；表头：值"的表格拆成格；不是这种行时为空。"""
    text = "".join(unicodedata.normalize("NFKC", line).split()).strip(";。.")
    cells = text.split(";")
    ok = len(cells) > 1 and all(all(c.partition(":")[::2]) for c in cells)
    return cells if ok else []


def table_row(quote: str, text: str) -> str | None:
    """引文只摘了表格一行里的几格：每一格都要和同一行的某格完全一样，返回整行。

    普通句子不走这里：跳过中间的话可能漏掉条件。
    """
    want = _cells(quote)
    if not want:
        return None
    return next((x for x in text.split("\n") if set(want) <= set(_cells(x))), None)
