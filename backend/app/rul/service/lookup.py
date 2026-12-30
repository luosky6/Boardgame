"""规则速查：按名称查讲解、说明和规则书条目（S53）。不调用模型，不保存查询的词。

规则书条目只按标题查、有数量上限，没有列出全部条目的办法（rules-assistant.md §4 第 11 条）。
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.rul.layout import prose
from app.rul.models import RuleKb, RuleLessonStep
from app.rul.schemas import LookupIn, LookupOut, LookupUnit
from app.rul.service import entry, lesson, limits
from app.rul.service import lesson_path as paths
from app.rul.service.lesson_path import Situation
from app.rul.service.retrieval import Doc, load_index
from app.rul.service.texts import squash

PER_MINUTE = 30
UNITS_MAX, NOTES_MAX, ENTRIES_MAX = 6, 4, 4
ENTRY_CHARS_MIN = 2  # 只输入一个字时不查规则书条目，避免借常见字翻看整本
SNIPPET = 48


def words(q: str, synonyms: Iterable[tuple[tuple[str, ...], str]]) -> list[str]:
    """要找的词：输入的词在最前，加上同一个东西的译名和俗称。

    完全对上某一组译名时只用这一组；否则用包含输入的那些组（"反转" → "反转牌"）。
    """
    key = squash(q)
    if not key:
        return []
    groups = [[squash(x) for x in (term, *aliases)] for aliases, term in synonyms]
    hit = [g for g in groups if key in g]
    if not hit and len(key) > 1:
        hit = [g for g in groups if any(key in x for x in g)]
    return list(dict.fromkeys([key, *(x for g in hit for x in g if x)]))


def _has(text: str, keys: Sequence[str]) -> bool:
    flat = squash(text)
    return any(k in flat for k in keys)


def rank(title: str, body: str, keys: Sequence[str]) -> int | None:
    """越小越靠前：标题正好是这个词、标题里有、正文里有；都没有返回空。"""
    if squash(title) in keys:
        return 0
    if _has(title, keys):
        return 1
    return 2 if _has(body, keys) else None


def snippet(text: str, keys: Sequence[str]) -> str:
    """正文里第一次出现这个词的那一行；太长时从这个词附近截取。"""
    lines = [x.strip() for x in prose(text).split("\n") if x.strip() and x.strip()[0] != "▦"]
    line = next((x for x in lines if _has(x, keys)), lines[0] if lines else "")
    if len(line) <= SNIPPET:
        return line
    low = line.lower()
    at = min((i for k in keys if (i := low.find(k)) >= 0), default=0)
    start = max(0, min(at - 12, len(line) - SNIPPET))
    tail = "…" if start + SNIPPET < len(line) else ""
    return ("…" if start else "") + line[start : start + SNIPPET] + tail


def find_sections(docs: Iterable[Doc], keys: Sequence[str]) -> list[Doc]:
    if not keys or len(keys[0]) < ENTRY_CHARS_MIN:
        return []
    # 两个字母的片段（"th"、"er"）几乎每条标题都有，也不查
    short = {k for k in keys if len(k) < (3 if k.isascii() and k.isalpha() else ENTRY_CHARS_MIN)}
    usable = [k for k in keys if k not in short]
    if not usable:
        return []
    found = [d for d in docs if not d.is_patch and _has(d.title, usable)]
    return sorted(found, key=lambda d: squash(d.title) not in usable)


async def _units(
    session: AsyncSession, kb: RuleKb, at: Situation, roles: frozenset[str]
) -> list[RuleLessonStep] | None:
    """本桌人数和扩展适用、已确认的单元，包括全部角色；这种人数不能学时返回空。"""
    steps = await lesson.steps_of(session, kb.id)
    seats = await lesson.players_of(session, kb, at.exts)
    if at.players not in seats.counts or not paths.route(steps, at).ready:
        return None
    every = Situation(at.players, at.exts, roles)
    return [x for x in paths.choose(steps, every) if paths.confirmed(x)]


async def lookup(
    session: AsyncSession, edition_id: uuid.UUID, data: LookupIn, *, principal: Principal
) -> LookupOut:
    table_id = await lesson.enter(session, principal, data.table_id)
    limits.check({f"lookup:{principal.user_id}": PER_MINUTE})
    kb = await lesson.published(session, edition_id)
    index = await load_index(session, kb)
    keys = words(data.q, index.synonyms)
    at = await lesson.situation(session, kb, table_id, data, staff=principal.has("rul.ask"))
    # 只列本桌用得到的角色：没用的扩展的角色，正文接口不给看
    names = {r.code: r.name for r in lesson.roles_of(kb, at.exts)} if at else {}
    units = await _units(session, kb, at, frozenset(names)) if at else None
    if not keys:
        return LookupOut(need_players=at is None, units=[], notes=[], entries=[], more=False)

    ranked = [(r, x) for x in units or [] if (r := rank(x.title, prose(x.text), keys)) is not None]
    ranked.sort(key=lambda p: p[0])
    sections = find_sections(index.docs.values(), keys)
    codes = [d.code for d in sections[:ENTRIES_MAX]]
    # 已经附在上面条目里的说明不重复列
    notes = [
        d
        for d in index.docs.values()
        if d.is_patch and _has(d.text, keys) and not set(codes) & set(d.sections)
    ]
    notes.sort(key=lambda d: entry.NOTE_ORDER.index(d.kind))
    return LookupOut(
        need_players=at is None,
        units=[
            LookupUnit(
                id=x.id,
                kind=x.kind,  # type: ignore[arg-type]
                title=x.title,
                role=next((r for r in x.when.get("roles") or [] if r in names), None),
                role_names=[names[r] for r in x.when.get("roles") or [] if r in names],
                snippet=snippet(x.text, keys),
            )
            for _, x in ranked[:UNITS_MAX]
        ],
        notes=[entry.note(d) for d in notes[:NOTES_MAX]],
        entries=await entry.entries(session, kb, index.docs, codes, {}),
        more=len(ranked) > UNITS_MAX or len(notes) > NOTES_MAX or len(sections) > ENTRIES_MAX,
    )
