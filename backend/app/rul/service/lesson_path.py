"""按本桌情况选讲解单元（S31 spec §4~§7）。都是纯函数，不碰数据库。

目录、取正文、提问带的单元、"看这一步的讲解"、后台预览和缺项检查都用这里，结果才一致。
"""

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from app.rul.layout import spoken

OPENING, LATER, ROLE = "OPENING", "LATER", "ROLE"

# 确认过又被系统退回的（依据改过、学完测试答错），或还没审就被标上的
CHANGED, TEST = "CHANGED", "TEST"

REQUIRED = ("GOAL", "SETUP", "TURN", "END")
# 开局前按这个顺序起草（docs/domain/teaching-template.md），店长可以再调
TEMPLATE = ("GOAL", "SETUP", "TURN", "ACTION", "PITFALL", "ROLE", "END", "DEMO")
OPENING_MAX, OPENING_CHARS = 16, 2500  # 每条路线开局前的单元数和正文合计
PLAYERS_MAX = 20


class Step(Protocol):
    """RuleLessonStep 里用到的字段。"""

    id: Any
    kind: Any
    stage: Any
    when: Any
    title: Any
    text: Any
    example: Any
    refs: Any
    trigger: Any
    confirmed_at: Any
    note: Any


@dataclass(frozen=True)
class Situation:
    """一桌的情况。roles 为空 = 还没定；店员看全部角色时放全部编号。"""

    players: int
    exts: frozenset[str] = frozenset()  # 扩展的 key
    roles: frozenset[str] = frozenset()


def fits(step: Step, at: Situation) -> bool:
    w: dict[str, Any] = step.when
    return (
        (w.get("min_players") or 1) <= at.players <= (w.get("max_players") or PLAYERS_MAX)
        and set(w.get("exts") or ()) <= at.exts
        and not set(w.get("not_exts") or ()) & at.exts
        and (not w.get("roles") or bool(set(w["roles"]) & at.roles))
    )


def confirmed(step: Step) -> bool:
    at: datetime | None = step.confirmed_at
    return at is not None


def _solo(step: Step) -> bool:
    return step.when.get("max_players") == 1


@dataclass(frozen=True)
class Route:
    """本桌适用的开局前单元够不够用。"""

    units: int
    chars: int
    missing: tuple[str, ...]  # 缺的必需种类
    waiting: int  # 没确认的，包括被退回的
    blocked: bool  # 有从没审过的，或一段确认过的都没有
    solo: bool  # 单人时有没有写给单人的内容

    @property
    def ready(self) -> bool:
        return not self.missing and not self.blocked and self.solo


def route(steps: Iterable[Step], at: Situation) -> Route:
    # 第一回合是可选的，没确认也不影响整条路线
    found = [x for x in steps if x.stage == OPENING and x.kind != "DEMO" and fits(x, at)]
    have = {x.kind for x in found}
    return Route(
        units=len(found),
        chars=sum(len(spoken(x.text)) for x in found),
        missing=tuple(k for k in REQUIRED if k not in have),
        waiting=sum(not confirmed(x) for x in found),
        blocked=any(not confirmed(x) and not returned(x) for x in found)
        or not any(confirmed(x) for x in found),
        # 单人有单独的玩法，不能套用多人的内容
        solo=at.players > 1 or any(_solo(x) for x in found),
    )


def choose[S: Step](steps: Sequence[S], at: Situation) -> list[S]:
    """本桌适用的单元，按店长排的顺序；开局前、角色、用到再看依次排。包括没确认的。"""
    order = (OPENING, ROLE, LATER)
    return sorted((x for x in steps if fits(x, at)), key=lambda x: order.index(x.stage))


def returned(step: Step) -> bool:
    """被系统退回、等店长再核对：只跳过这一段，不关掉整款教学（S31 §5）。"""
    return not confirmed(step) and step.note in (CHANGED, TEST)


def rev(step: Step) -> str:
    """单元的短标识：内容或依据改了就变，改顺序不变。"""
    body = json.dumps(
        [step.title, step.text, step.example, step.trigger, step.refs], ensure_ascii=False
    )
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def combos(keys: Sequence[str]) -> list[frozenset[str]]:
    """要检查的扩展组合：不带、带单个、带全部。"""
    out = [frozenset[str](), *(frozenset([k]) for k in keys)]
    if len(keys) > 1:
        out.append(frozenset(keys))
    return out


def any_ready(steps: Sequence[Step], ext_keys: Sequence[str]) -> bool:
    """有没有哪一种人数和扩展能学。"""
    return any(
        route(steps, Situation(n, exts)).ready
        for exts in combos(ext_keys)
        for n in range(1, PLAYERS_MAX + 1)
    )


@dataclass(frozen=True)
class Check:
    players: int
    exts: frozenset[str]
    route: Route
    issues: tuple[str, ...] = field(default=())


def _no_demo(steps: Sequence[Step], at: Situation) -> bool:
    """缺"跟着走第一回合"。各角色玩法不同时，可以改为每个角色各写一份。"""
    if any(x.kind == "DEMO" and x.stage == OPENING and fits(x, at) for x in steps):
        return False
    units: dict[str, set[str]] = {}
    for x in steps:
        for r in x.when.get("roles") or ():
            if x.stage == ROLE and fits(x, Situation(at.players, at.exts, frozenset({r}))):
                units.setdefault(r, set()).add(x.kind)
    return not units or any("DEMO" not in kinds for kinds in units.values())


def check(steps: Sequence[Step], exts: frozenset[str], players: Iterable[int]) -> list[Check]:
    """各种人数的缺项。没有写单人内容的，单人不算缺，只是不提供。"""
    out = []
    for n in players:
        r = route(steps, Situation(n, exts))
        if not r.solo:
            out.append(Check(n, exts, r, ("NO_SOLO",)))
            continue
        issues = [f"MISSING_{k}" for k in r.missing]
        # 只提醒，不影响能不能用
        issues += ["MISSING_DEMO"] if _no_demo(steps, Situation(n, exts)) else []
        issues += ["WAITING"] if r.waiting else []
        issues += ["TOO_MANY"] if r.units > OPENING_MAX else []
        issues += ["TOO_LONG"] if r.chars > OPENING_CHARS else []
        out.append(Check(n, exts, r, tuple(issues)))
    return out


def explain[S: Step](
    steps: Sequence[S], at: Situation, cited: Iterable[str], skip: Any = None
) -> S | None:
    """回答的引用正好是某个单元的依据：给重合最多的那个，一样多时给依据最少的（最专门）。"""
    codes = set(cited)
    if not codes or not route(steps, at).ready:
        return None
    found = [x for x in choose(steps, at) if confirmed(x) and x.id != skip and codes & set(x.refs)]
    return min(found, key=lambda x: (-len(codes & set(x.refs)), len(x.refs)), default=None)
