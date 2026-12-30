"""把规则小节整理成给人看的条目（RuleEntry）：回答的依据和按名称查到的条目共用。"""

from collections.abc import Mapping, Sequence
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rul.models import RuleKb, RuleSection
from app.rul.schemas import RuleEntry, RuleNote, RuleSegment
from app.rul.service.retrieval import Doc
from app.rul.service.texts import chinese, display, mark

NOTE_ORDER = ("ERRATA", "FAQ", "UNCLEAR", "HOUSE", "PITFALL")


def _original(text: str, language: str) -> Literal["EN", "OTHER"] | None:
    """是不是中文看文字；是哪种外文看规则库登记的语言，认不出就只说是外文。"""
    if chinese(text):
        return None
    return "EN" if language.strip().lower().startswith(("英", "en")) else "OTHER"


def note(p: Doc, marked: bool = False) -> RuleNote:
    return RuleNote(
        kind=p.kind,  # type: ignore[arg-type]
        basis=p.label,
        text=display(p.text),
        marked=marked,
    )


async def entries(
    session: AsyncSession,
    kb: RuleKb,
    docs: Mapping[str, Doc],
    shown: Sequence[str],
    quotes: Mapping[str, list[str]],
) -> list[RuleEntry]:
    """shown 是小节编号；quotes 是每个编号要标出来的句子。相关补丁附在小节下面，勘误在前。"""
    if not shown:
        return []
    texts: dict[str, str] = {}  # 按整份资料判断语言，单独一段可能只有数字
    for d in docs.values():
        if not d.is_patch:
            texts[d.doc] = texts.get(d.doc, "") + d.text
    # 来历单独取：补标来历不改内容版本号，缓存的索引里没有
    origins = dict(
        (
            await session.execute(
                select(RuleSection.code, RuleSection.origin).where(
                    RuleSection.kb_id == kb.id, RuleSection.code.in_(shown)
                )
            )
        )
        .tuples()
        .all()
    )
    out = []
    for code in shown:
        d = docs[code]
        notes = [p for p in docs.values() if p.is_patch and code in p.sections]
        notes.sort(key=lambda p: NOTE_ORDER.index(p.kind))
        out.append(
            RuleEntry(
                label=d.label,
                title="" if d.text.startswith(d.title) else d.title,  # 正文开头已有，不重复
                original=_original(texts[d.doc], kb.language),
                origin=origins.get(code),  # type: ignore[arg-type]
                segments=[
                    RuleSegment(text=t, marked=m) for t, m in mark(d.text, quotes.get(code, []))
                ],
                notes=[note(p, p.code in quotes) for p in notes],
            )
        )
    return out
