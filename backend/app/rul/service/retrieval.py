"""检索：向量 + 关键词，按排名合并（plan §4.1）。索引在内存里，每份知识库一个。"""

import math
import re
import uuid
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rul.adapters.embedder import TextEmbedder
from app.rul.models import (
    PITFALL,
    WHOLE,
    RuleChunk,
    RuleKb,
    RulePatch,
    RuleQuestion,
    RuleSection,
    RuleSynonym,
)
from app.rul.service.texts import plain, question_hash, squash

TOP_EACH = 20
TOP_SECTIONS = 8
RELATED_MAX, RELATED_FROM = 2, 5
CONTEXT_MAX_CHARS = 12_000
CHUNK_SIZE, CHUNK_STEP = 220, 160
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
    covers: tuple[str, ...] = ()  # 小节：合并了哪些小节
    sections: tuple[str, ...] = ()  # 补丁卡：挂靠哪些小节
    supersedes: tuple[tuple[str, str], ...] = ()  # 补丁卡：(小节, 被取代的原文)

    def render(self) -> str:
        kind = "补丁" if self.is_patch else "规则"
        head = f"[{self.code}] {kind} · {self.label}"
        if self.title:
            head += f" · {self.title}"
        return f"{head}\n{plain(self.text)}"


def split_chunks(title: str, text: str) -> list[str]:
    body = f"{title}\n{plain(text)}" if title else plain(text)
    out = []
    for start in range(0, max(1, len(body) - (CHUNK_SIZE - CHUNK_STEP)), CHUNK_STEP):
        piece = body[start : start + CHUNK_SIZE]
        out.append(f"{title} {piece}" if start and title else piece)
    return out


def _grams(text: str) -> list[str]:
    t = squash(text)
    return [t[i : i + 2] for i in range(len(t) - 1)] + re.findall(r"\d+", t) * 2


@dataclass
class KbIndex:
    kb_id: uuid.UUID
    name: str
    embed_model: str | None
    docs: dict[str, Doc]
    synonyms: list[tuple[tuple[str, ...], str]]
    owners: list[str]
    vectors: np.ndarray | None
    whole: bool = False  # 新格式：整份规则包交给模型（S29）
    includes: tuple[tuple[str, str | None], ...] = ()  # 包含的扩展：(名称, 版本)
    sources: tuple[dict[str, Any], ...] = ()  # rule_kb.sources
    questions: list[tuple[str, tuple[str, ...]]] = field(
        default_factory=list
    )  # (问题, 答案所在编号)
    _tf: dict[str, Counter[str]] = field(default_factory=dict)
    _df: Counter[str] = field(default_factory=Counter)
    _avg: float = 1.0

    def __post_init__(self) -> None:
        self._tf = {c: Counter(_grams(f"{d.title}\n{d.text}")) for c, d in self.docs.items()}
        self._df = Counter(g for tf in self._tf.values() for g in tf)
        self._avg = max(1.0, sum(sum(t.values()) for t in self._tf.values()) / len(self._tf))

    @property
    def full_text(self) -> str:
        """整本规则：小节在前、补丁在后，顺序固定，便于命中服务商缓存。合并版小节不重复放。"""
        docs = [d for d in self.docs.values() if not d.covers]
        return "\n\n".join(d.render() for d in sorted(docs, key=lambda d: d.is_patch))

    def expand(self, question: str) -> str:
        terms = [t for aliases, t in self.synonyms if any(a in question for a in aliases)]
        return " ".join([question, *dict.fromkeys(terms)])

    def _keyword(self, query: str) -> list[str]:
        scores: dict[str, float] = defaultdict(float)
        n = len(self.docs)
        for g in set(_grams(query)):
            if not (df := self._df.get(g)):
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for code, tf in self._tf.items():
                if g in tf:
                    norm = 1.2 * (0.25 + 0.75 * tf.total() / self._avg)
                    scores[code] += idf * tf[g] * 2.2 / (tf[g] + norm)
        return sorted(scores, key=lambda c: -scores[c])[:TOP_EACH]

    def _vector(self, query: str, embedder: TextEmbedder | None) -> list[str]:
        if self.vectors is None or embedder is None or embedder.name != self.embed_model:
            return []  # 降级：只用关键词
        best: dict[str, float] = {}
        for owner, score in zip(self.owners, self.vectors @ embedder.query(query), strict=True):
            best[owner] = max(best.get(owner, -1.0), float(score))
        return sorted(best, key=lambda c: -best[c])[:TOP_EACH]

    def search(self, question: str, embedder: TextEmbedder | None) -> list[Doc]:
        """返回交给模型的资料：补丁卡在前，小节在后。"""
        # 句尾有没有问号、全角还是半角，不应该影响找到哪些资料
        query = self.expand(question.rstrip(" ?？!！。."))
        fused: dict[str, float] = defaultdict(float)
        for weight, ranked in (
            (1.0, self._keyword(query)),
            (1.5, self._vector(query, embedder)),
        ):
            for i, code in enumerate(ranked):
                fused[code] += weight / (20 + i)
        order = [self.docs[c] for c in sorted(fused, key=lambda c: -fused[c])]
        sections = [d for d in order if not d.is_patch][:TOP_SECTIONS]
        merged = {c for d in sections for c in d.covers}
        sections = [d for d in sections if d.code not in merged]
        kept: list[Doc] = []
        size = 0
        for d in sections:
            size += len(d.text)
            if kept and size > CONTEXT_MAX_CHARS:
                break
            kept.append(d)
        shown = {d.code for d in kept} | {c for d in kept for c in d.covers}
        direct = {d.code for d in order[:TOP_SECTIONS] if d.is_patch}
        patches = [
            d
            for d in self.docs.values()
            if d.is_patch and (d.code in direct or shown & set(d.sections))
        ]
        return patches + kept

    def _near(self, codes: Iterable[str]) -> set[str]:
        """编号本身、补丁卡挂靠的小节、合并小节包含的小节，算作同一处规则。"""
        out = set(codes)
        for c in list(out):
            if d := self.docs.get(c):
                out |= {*d.sections, *d.covers}
        return out

    def related(
        self,
        cited: list[str],
        found: list[str],
        asked: Iterable[str],
        before: Iterable[str] = (),
    ) -> list[str]:
        """从事先写好的常问问题里挑相关的：先看引用的条目，再看检索排在前面的。不调用模型。

        补丁卡一张只讲一件事，本次或前几轮（before）引用过它，就等于答过对应的问题，不再推荐。
        """
        answered = {c for c in (*cited, *before) if (d := self.docs.get(c)) and d.is_patch}
        skip = {question_hash(q) for q in asked}
        skip |= {question_hash(text) for text, refs in self.questions if answered & set(refs)}
        out: list[str] = []
        for codes in (cited, *([c] for c in found[:RELATED_FROM])):
            near = self._near(codes)
            for text, refs in self.questions:
                if question_hash(text) not in skip and near & self._near(refs):
                    skip.add(question_hash(text))
                    out.append(text)
                    if len(out) == RELATED_MAX:
                        return out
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
            covers=tuple(s.covers),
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
            supersedes=tuple((o["section"], o["text"]) for o in p.supersedes),
        )
    chunks = (
        await session.execute(
            select(RuleChunk.ref_code, RuleChunk.vec)
            .where(RuleChunk.kb_id == kb.id, RuleChunk.ref_code.in_(docs))
            .order_by(RuleChunk.id)
        )
    ).all()
    synonyms = await session.scalars(
        select(RuleSynonym).where(RuleSynonym.kb_id == kb.id).order_by(RuleSynonym.id)
    )
    questions = await session.scalars(
        select(RuleQuestion).where(RuleQuestion.kb_id == kb.id).order_by(*QUESTION_ORDER)
    )
    index = KbIndex(
        kb_id=kb.id,
        name=kb.name,
        embed_model=kb.embed_model,
        whole=kb.format == WHOLE,
        includes=tuple((x["name"], x["edition_id"]) for x in kb.includes),
        sources=tuple(kb.sources),
        docs=docs,
        synonyms=[(tuple(x.aliases), x.term) for x in synonyms],
        owners=[c for c, _ in chunks],
        questions=[(q.text, tuple(q.refs)) for q in questions],
        vectors=np.array([v for _, v in chunks], dtype=np.float32) if chunks else None,
    )
    _cache[key] = index
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return index
