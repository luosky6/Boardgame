"""规则库读进内存的样子：小节、补丁卡、译名和常问问题，每份知识库一个。"""

import uuid
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rul.models import (
    PITFALL,
    RuleKb,
    RulePatch,
    RuleQuestion,
    RuleSection,
    RuleSynonym,
)
from app.rul.service.texts import question_hash

RELATED_MAX = 2
USABLE_PATCH = ("AUTO", "STAFF", "UNCLEAR")
# 易错点在前，其余按资料里的顺序
QUESTION_ORDER = ((RuleQuestion.kind != PITFALL), RuleQuestion.position)


@dataclass(frozen=True)
class Doc:
    """一个可引用的单位：规则小节或补丁卡。"""

    code: str
    label: str  # 显示给用户的出处
    title: str
    text: str
    is_patch: bool = False
    kind: str = ""  # 补丁卡：ERRATA / FAQ / PITFALL / UNCLEAR
    unclear: bool = False
    ext: str = ""  # 小节：只属于哪个扩展（名称）
    doc: str = ""  # 小节：来自哪份资料
    sections: tuple[str, ...] = ()  # 补丁卡：挂靠哪些小节


@dataclass
class KbIndex:
    kb_id: uuid.UUID
    name: str
    docs: dict[str, Doc]
    synonyms: list[tuple[tuple[str, ...], str]]
    includes: tuple[tuple[str, str | None], ...] = ()  # 包含的扩展：(名称, 版本)
    sources: tuple[dict[str, Any], ...] = ()  # rule_kb.sources
    questions: list[tuple[str, tuple[str, ...]]] = field(
        default_factory=list
    )  # (问题, 答案所在编号)

    def _near(self, codes: Iterable[str]) -> set[str]:
        """编号本身和补丁卡挂靠的小节，算作同一处规则。"""
        out = set(codes)
        for c in list(out):
            if d := self.docs.get(c):
                out |= set(d.sections)
        return out

    def related(
        self,
        cited: list[str],
        asked: Iterable[str],
        before: Iterable[str] = (),
    ) -> list[str]:
        """从事先写好的常问问题里挑相关的：看它们的答案是不是在引用的条目里。不调用模型。

        补丁卡一张只讲一件事，本次或前几轮（before）引用过它，就等于答过对应的问题，不再推荐。
        """
        answered = {c for c in (*cited, *before) if (d := self.docs.get(c)) and d.is_patch}
        skip = {question_hash(q) for q in asked}
        skip |= {question_hash(text) for text, refs in self.questions if answered & set(refs)}
        out: list[str] = []
        near = self._near(cited)
        for text, refs in self.questions:
            if question_hash(text) not in skip and near & self._near(refs):
                skip.add(question_hash(text))
                out.append(text)
                if len(out) == RELATED_MAX:
                    break
        return out


_CACHE_SIZE = 8
_cache: OrderedDict[tuple[uuid.UUID, int], KbIndex] = OrderedDict()


def clear_cache() -> None:
    _cache.clear()


async def load_index(session: AsyncSession, kb: RuleKb) -> KbIndex:
    """发布后的内容不再修改；草稿每改一次 revision 加 1，按两者一起缓存。"""
    key = (kb.id, kb.revision)
    if (hit := _cache.get(key)) is not None:
        _cache.move_to_end(key)
        return hit
    names = {s["doc"]: s["name"] for s in kb.sources}
    exts = {x["key"]: x["name"] for x in kb.includes}
    docs: dict[str, Doc] = {}
    for s in await session.scalars(
        select(RuleSection).where(RuleSection.kb_id == kb.id).order_by(RuleSection.id)
    ):
        docs[s.code] = Doc(
            code=s.code,
            label=f"{names.get(s.doc, s.doc)}第 {s.page} 页",
            title=s.title,
            text=s.text,
            ext=exts.get(s.ext or "", ""),
            doc=s.doc,
        )
    for p in await session.scalars(
        select(RulePatch)
        .where(RulePatch.kb_id == kb.id, RulePatch.status.in_(USABLE_PATCH))
        .order_by(RulePatch.id)
    ):
        docs[p.code] = Doc(
            code=p.code,
            label=p.basis,
            title="",
            text=p.text,
            is_patch=True,
            kind=p.kind,
            unclear=p.kind == "UNCLEAR" or p.status == "UNCLEAR",
            sections=tuple(p.sections),
        )
    synonyms = await session.scalars(
        select(RuleSynonym).where(RuleSynonym.kb_id == kb.id).order_by(RuleSynonym.id)
    )
    questions = await session.scalars(
        select(RuleQuestion).where(RuleQuestion.kb_id == kb.id).order_by(*QUESTION_ORDER)
    )
    index = KbIndex(
        kb_id=kb.id,
        name=kb.name,
        includes=tuple((x["name"], x["edition_id"]) for x in kb.includes),
        sources=tuple(kb.sources),
        docs=docs,
        synonyms=[(tuple(x.aliases), x.term) for x in synonyms],
        questions=[(q.text, tuple(q.refs)) for q in questions],
    )
    _cache[key] = index
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return index
