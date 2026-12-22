"""采购录入（S27e，AGT-09）：名称查重（只读）和整单入库。

整单在调用方的一个事务里，逐行调用已有的新建作品、版本、库存和采购信息函数（各自写审计）；
任何一行失败就抛错，错误里带第几行，由调用方回滚。
"""

import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict
from app.core.store import current_store_id
from app.gam import codes
from app.gam.models import BASE, EXPANSION, RETIRED, GameCopy, GameEdition, GameTitle
from app.gam.schemas import (
    CopyIn,
    CopyPurchaseIn,
    EditionIn,
    IntakeEdition,
    IntakeLine,
    IntakeTitle,
    PurchaseOrderIn,
    PurchaseOrderOut,
    TitleIn,
)
from app.gam.service.catalog import create_edition, create_title
from app.gam.service.copies import create_copies
from app.gam.service.purchase import set_purchase

CANDIDATES = 5
SIMILAR = 0.75


def norm(name: str) -> str:
    """比较名称用：统一全角半角和大小写，只留文字和数字。全是符号的名字保留原样。"""
    text = unicodedata.normalize("NFKC", name).casefold()
    return "".join(c for c in text if c.isalnum()) or text.strip()


@dataclass
class EditionHit:
    id: uuid.UUID
    name: str
    language: str
    copies: int = 0  # 未退役的盒数


@dataclass
class TitleHit:
    id: uuid.UUID
    code: str
    name: str
    kind: str
    exact: bool
    editions: list[EditionHit] = field(default_factory=list)
    purchase_days: set[date] = field(default_factory=set)


def _score(wanted: set[str], have: set[str]) -> float:
    if wanted & have:
        return 2.0
    best = 0.0
    for a in wanted:
        for b in have:
            if min(len(a), len(b)) >= 2 and (a in b or b in a):
                best = max(best, 1.0)
            else:
                best = max(best, SequenceMatcher(None, a, b).ratio())
    return best if best >= SIMILAR else 0.0


async def match_titles(session: AsyncSession, queries: list[list[str]]) -> list[list[TitleHit]]:
    """每一项是同一款作品的几个名字（名称、别名）。有完全相同的就只返回完全相同的，
    否则返回最多 5 个相近的。包括未上架的作品。"""
    rows = (
        await session.execute(
            select(GameTitle.id, GameTitle.code, GameTitle.name, GameTitle.aliases, GameTitle.kind)
            .where(GameTitle.store_id == current_store_id())
            .order_by(GameTitle.code)
        )
    ).all()
    index = [(r, {norm(n) for n in (r.name, *(r.aliases or []))}) for r in rows]
    picked: list[list[TitleHit]] = []
    for names in queries:
        wanted = {norm(n) for n in names if n.strip()}
        scored = [(s, r) for r, have in index if (s := _score(wanted, have)) > 0]
        exact = [x for x in scored if x[0] == 2.0]
        best = exact or sorted(scored, key=lambda x: -x[0])[:CANDIDATES]
        picked.append([TitleHit(r.id, r.code, r.name, r.kind, exact=bool(exact)) for _, r in best])
    await _fill(session, [h for hits in picked for h in hits])
    return picked


async def _fill(session: AsyncSession, hits: list[TitleHit]) -> None:
    ids = {h.id for h in hits}
    if not ids:
        return
    editions: dict[uuid.UUID, list[EditionHit]] = {}
    days: dict[uuid.UUID, set[date]] = {}
    for e, copies in await session.execute(
        select(GameEdition, func.count(GameCopy.asset_id))
        .outerjoin(GameCopy, (GameCopy.edition_id == GameEdition.id) & (GameCopy.status != RETIRED))
        .where(GameEdition.title_id.in_(ids))
        .group_by(GameEdition.id)
        .order_by(GameEdition.code)
    ):
        editions.setdefault(e.title_id, []).append(EditionHit(e.id, e.name, e.language, copies))
    for title_id, day in await session.execute(
        select(GameEdition.title_id, GameCopy.purchased_on)
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .where(GameEdition.title_id.in_(ids), GameCopy.purchased_on.is_not(None))
        .distinct()
    ):
        days.setdefault(title_id, set()).add(day)
    for h in hits:
        h.editions = editions.get(h.id, [])
        h.purchase_days = days.get(h.id, set())


# ---------- 整单入库 ----------


@dataclass
class _Done:
    """这一单里已经新建的作品和版本：同款的后面几行直接用。"""

    titles: dict[str, uuid.UUID] = field(default_factory=dict)
    editions: dict[tuple[uuid.UUID, str, str], uuid.UUID] = field(default_factory=dict)


async def _exact(session: AsyncSession, name: str) -> list[TitleHit]:
    (hits,) = await match_titles(session, [[name]])
    return [h for h in hits if h.exact]


async def _title(
    session: AsyncSession, data: IntakeTitle, done: _Done, *, actor: Principal
) -> uuid.UUID:
    key = norm(data.name)
    if key in done.titles:
        return done.titles[key]
    if await _exact(session, data.name):
        raise Conflict("GAM_TITLE_EXISTS", f"库里已经有同名作品：{data.name}")
    base_id: uuid.UUID | None = None
    if data.base_name:
        bases = [h for h in await _exact(session, data.base_name) if h.kind == BASE]
        if len(bases) != 1:
            raise AppError("GAM_BASE_NOT_FOUND", f"找不到所属的基础作品：{data.base_name}")
        base_id = bases[0].id
    created = await create_title(
        session,
        TitleIn(
            **data.model_dump(exclude={"base_name"}),
            kind=EXPANSION if base_id else BASE,
            base_title_id=base_id,
        ),
        actor=actor,
    )
    done.titles[key] = created.id
    return created.id


async def _edition(
    session: AsyncSession,
    title_id: uuid.UUID,
    data: IntakeEdition,
    done: _Done,
    *,
    actor: Principal,
) -> uuid.UUID:
    key = (title_id, norm(data.name), norm(data.language))
    if key not in done.editions:
        created = await create_edition(
            session, EditionIn(title_id=title_id, **data.model_dump()), actor=actor
        )
        done.editions[key] = created.id
    return done.editions[key]


async def _line(
    session: AsyncSession,
    line: IntakeLine,
    order: PurchaseOrderIn,
    done: _Done,
    *,
    actor: Principal,
) -> list[str]:
    edition_id = line.edition_id
    if edition_id is None:
        assert line.edition is not None
        title_id = line.title_id
        if title_id is None:
            assert line.title is not None
            title_id = await _title(session, line.title, done, actor=actor)
        edition_id = await _edition(session, title_id, line.edition, done, actor=actor)
    copies = await create_copies(
        session, CopyIn(edition_id=edition_id, count=line.count), actor=actor
    )
    # 只设有值的字段：没写的留空表示未知
    known = {
        "purchase_price_fen": line.unit_price_fen,
        "purchased_on": order.purchased_on,
        "purchase_channel": order.purchase_channel,
    }
    known = {k: v for k, v in known.items() if v is not None}
    if known:
        await set_purchase(
            session, CopyPurchaseIn(copy_ids=[c.id for c in copies], **known), actor=actor
        )
    return [c.code for c in copies]


async def enter_order(
    session: AsyncSession, data: PurchaseOrderIn, *, actor: Principal
) -> PurchaseOrderOut:
    await codes.lock(session, current_store_id())  # 查重和新建之间不让别人插进同名作品
    done = _Done()
    out: dict[int, list[str]] = {}
    # 新扩展放到最后：它的基础作品可能也在这一单里
    order = sorted(
        range(len(data.lines)),
        key=lambda i: bool((t := data.lines[i].title) and t.base_name),
    )
    for i in order:
        try:
            out[i] = await _line(session, data.lines[i], data, done, actor=actor)
        except AppError as e:
            e.message = f"第 {i + 1} 行：{e.message}"
            e.details = {**e.details, "line": i + 1}
            raise
    return PurchaseOrderOut(
        titles_created=len(done.titles),
        editions_created=len(done.editions),
        copies=[c for i in sorted(out) for c in out[i]],
        total_fen=sum(x.count * (x.unit_price_fen or 0) for x in data.lines),
    )
