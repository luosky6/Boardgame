"""作品目录：作品与扩展、词表、版本、版本关系、搜索（GAM-01/02/03）。"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, exists, func, literal, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import codes
from app.gam.models import (
    ARRIVED,
    BASE,
    CATEGORY,
    EXPANSION,
    MECHANIC,
    ON_SHELF,
    ON_TABLE,
    STAFF_TAG,
    SUBCATEGORY,
    Asset,
    EditionRelation,
    GameCopy,
    GameEdition,
    GameTitle,
    TitleRating,
    TitleTerm,
    VocabularyTerm,
)
from app.gam.schemas import (
    EditionIn,
    EditionOut,
    EditionUpdate,
    RatingSummary,
    RelationIn,
    RelationOut,
    TermIn,
    TermOut,
    TermUpdate,
    TitleBrief,
    TitleDetail,
    TitleIn,
    TitleRef,
    TitleUpdate,
    TutorialLink,
)
from app.gam.service.settings import get_settings
from app.plt.service import audit


async def _flush_unique(session: AsyncSession, message: str) -> None:
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise Conflict("GAM_DUPLICATE", message) from exc


async def _audit(
    session: AsyncSession,
    actor: Principal,
    action: str,
    target_type: str,
    target_id: uuid.UUID,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before=before,
        after=after,
    )


# ---------- 词表 ----------


async def list_terms(session: AsyncSession, kind: str | None = None) -> list[TermOut]:
    stmt = select(VocabularyTerm).where(VocabularyTerm.store_id == current_store_id())
    if kind:
        stmt = stmt.where(VocabularyTerm.kind == kind)
    rows = await session.scalars(
        stmt.order_by(VocabularyTerm.kind, VocabularyTerm.sort, VocabularyTerm.name)
    )
    return [TermOut.model_validate(r) for r in rows]


async def create_term(session: AsyncSession, data: TermIn, *, actor: Principal) -> TermOut:
    if data.parent_id:
        parent = await session.get(VocabularyTerm, data.parent_id)
        if parent is None or parent.store_id != current_store_id() or parent.kind != CATEGORY:
            raise AppError("GAM_TERM_PARENT", "所属大类不存在")
    row = VocabularyTerm(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(row)
    await _flush_unique(session, f"词表中已有「{data.name}」")
    await session.refresh(row)
    out = TermOut.model_validate(row)
    await _audit(session, actor, "gam.term.create", "term", row.id, after=out.model_dump())
    return out


async def update_term(
    session: AsyncSession, term_id: uuid.UUID, data: TermUpdate, *, actor: Principal
) -> TermOut:
    row = await session.get(VocabularyTerm, term_id, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("GAM_TERM_NOT_FOUND", "词不存在")
    before = TermOut.model_validate(row).model_dump()
    row.name, row.sort, row.active = data.name, data.sort, data.active
    await _flush_unique(session, f"词表中已有「{data.name}」")
    out = TermOut.model_validate(row)
    await _audit(
        session, actor, "gam.term.update", "term", row.id, before=before, after=out.model_dump()
    )
    return out


async def _with_parents(session: AsyncSession, term_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """选了细分就带上所属大类（S54）。"""
    parents = await session.scalars(
        select(VocabularyTerm.parent_id).where(
            VocabularyTerm.id.in_(term_ids), VocabularyTerm.parent_id.is_not(None)
        )
    )
    return list(dict.fromkeys([*term_ids, *(p for p in parents if p)]))


async def _check_terms(
    session: AsyncSession, term_ids: list[uuid.UUID], keep: Iterable[uuid.UUID] = ()
) -> None:
    """词必须存在于本店词表；新选的词必须是启用状态（已关联的停用词可以保留）。"""
    ids = set(term_ids)
    if not ids:
        return
    rows = {
        r.id: r
        for r in await session.scalars(
            select(VocabularyTerm).where(
                VocabularyTerm.id.in_(ids), VocabularyTerm.store_id == current_store_id()
            )
        )
    }
    if missing := ids - rows.keys():
        raise AppError("GAM_TERM_NOT_FOUND", f"词不存在：{len(missing)} 个")
    kept = set(keep)
    inactive = [r.name for i, r in rows.items() if not r.active and i not in kept]
    if inactive:
        raise AppError("GAM_TERM_INACTIVE", f"这些词已停用，不能再选：{'、'.join(inactive)}")


async def _set_terms(session: AsyncSession, title_id: uuid.UUID, term_ids: list[uuid.UUID]) -> None:
    await session.execute(delete(TitleTerm).where(TitleTerm.title_id == title_id))
    for tid in dict.fromkeys(term_ids):
        session.add(TitleTerm(title_id=title_id, term_id=tid))
    await session.flush()


# ---------- 作品 ----------


async def _load_title(
    session: AsyncSession, title_id: uuid.UUID, *, lock: bool = False
) -> GameTitle:
    row = await session.get(GameTitle, title_id, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    return row


async def next_title_code(session: AsyncSession, kind: str, base: GameTitle | None) -> str:
    """分配作品编号（调用前须已拿 codes.lock）。"""
    existing = await codes.title_codes(session, current_store_id())
    if kind == BASE:
        return codes.base_code(codes.max_number(existing, codes.BASE_RE) + 1)
    assert base is not None
    pattern = codes.expansion_re(base.code)
    return codes.expansion_code(base.code, codes.max_number(existing, pattern) + 1)


async def create_title(session: AsyncSession, data: TitleIn, *, actor: Principal) -> TitleDetail:
    store_id = current_store_id()
    base: GameTitle | None = None
    if data.kind == EXPANSION:
        if data.base_title_id is None:
            raise AppError("GAM_BASE_REQUIRED", "扩展作品必须选择所属的基础作品")
        base = await _load_title(session, data.base_title_id)
        if base.kind != BASE:
            raise AppError("GAM_EXPANSION_OF_EXPANSION", "扩展不能再挂扩展，请选择基础作品")
    elif data.base_title_id is not None:
        raise AppError("GAM_BASE_NOT_ALLOWED", "基础作品不能有所属作品")
    term_ids = await _with_parents(session, data.term_ids)
    await _check_terms(session, term_ids)

    await codes.lock(session, store_id)
    if data.code:
        pattern = codes.BASE_RE if base is None else codes.expansion_re(base.code)
        example = "G0001" if base is None else codes.expansion_code(base.code, 1)
        codes.check_format(data.code, pattern, example)
        code = data.code
    else:
        code = await next_title_code(session, data.kind, base)

    fields = data.model_dump(exclude={"kind", "base_title_id", "code", "term_ids"})
    fields["tutorial_links"] = [link.model_dump() for link in data.tutorial_links]
    row = GameTitle(
        id=new_id(),
        store_id=store_id,
        code=code,
        kind=data.kind,
        base_title_id=base.id if base else None,
        **fields,
    )
    session.add(row)
    await _flush_unique(session, f"作品编号 {code} 已存在")
    await _set_terms(session, row.id, term_ids)
    await session.refresh(row)
    out = await get_title(session, row.id)
    await _audit(
        session, actor, "gam.title.create", "title", row.id, after={"code": code, "name": row.name}
    )
    return out


async def update_title(
    session: AsyncSession, title_id: uuid.UUID, data: TitleUpdate, *, actor: Principal
) -> TitleDetail:
    row = await _load_title(session, title_id, lock=True)
    if row.version != data.version:
        raise Conflict("GAM_VERSION_CONFLICT", "作品已在别处修改，请刷新后重试")
    current_terms = list(
        await session.scalars(select(TitleTerm.term_id).where(TitleTerm.title_id == row.id))
    )
    term_ids = await _with_parents(session, data.term_ids)
    await _check_terms(session, term_ids, keep=current_terms)
    before = (await get_title(session, row.id)).model_dump(mode="json")
    fields = data.model_dump(exclude={"version", "term_ids"})
    fields["tutorial_links"] = [link.model_dump() for link in data.tutorial_links]
    if row.arrival_status != ARRIVED and data.arrival_status == ARRIVED and not data.arrived_on:
        fields["arrived_on"] = today()  # 改为已到店且没填日期：记当天（S16 §2）
    for k, v in fields.items():
        setattr(row, k, v)
    row.version += 1
    await session.flush()
    await _set_terms(session, row.id, term_ids)
    out = await get_title(session, row.id)
    await _audit(
        session,
        actor,
        "gam.title.update",
        "title",
        row.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


async def _terms_by_title(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[VocabularyTerm]]:
    out: dict[uuid.UUID, list[VocabularyTerm]] = defaultdict(list)
    if not title_ids:
        return out
    rows = await session.execute(
        select(TitleTerm.title_id, VocabularyTerm)
        .join(VocabularyTerm, VocabularyTerm.id == TitleTerm.term_id)
        .where(TitleTerm.title_id.in_(title_ids))
        .order_by(VocabularyTerm.sort, VocabularyTerm.name)
    )
    for title_id, term in rows:
        out[title_id].append(term)
    return out


async def available_counts(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """每个作品的在架盒数（只计 ON_SHELF）。"""
    if not title_ids:
        return {}
    rows = await session.execute(
        select(GameEdition.title_id, func.count())
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .where(GameEdition.title_id.in_(title_ids), GameCopy.status == ON_SHELF)
        .group_by(GameEdition.title_id)
    )
    return {tid: n for tid, n in rows.tuples()}


async def on_table_counts(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """每个作品的在桌盒数（ON_TABLE，S14c 顾客端"在桌 N 盒"）。"""
    if not title_ids:
        return {}
    rows = await session.execute(
        select(GameEdition.title_id, func.count())
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .where(GameEdition.title_id.in_(title_ids), GameCopy.status == ON_TABLE)
        .group_by(GameEdition.title_id)
    )
    return {tid: n for tid, n in rows.tuples()}


def today() -> date:
    """上海日期（到店日期用）。"""
    return clock.now().astimezone(clock.DISPLAY_TZ).date()


async def rating_summaries(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, RatingSummary]:
    """每个作品的评分汇总：平均分（人数达到 gam.settings 的下限时）、人数、1~5 星分布。"""
    out: dict[uuid.UUID, RatingSummary] = {}
    if not title_ids:
        return out
    rows = await session.execute(
        select(TitleRating.title_id, TitleRating.stars, func.count())
        .where(TitleRating.title_id.in_(title_ids))
        .group_by(TitleRating.title_id, TitleRating.stars)
    )
    for tid, stars, n in rows.tuples():
        summary = out.setdefault(tid, RatingSummary())
        summary.dist[stars - 1] = n
        summary.count += n
    min_count = (await get_settings(session)).rating_min_count
    for summary in out.values():
        if summary.count >= min_count:
            total = sum((i + 1) * n for i, n in enumerate(summary.dist))
            summary.avg = round(total / summary.count, 1)
    return out


def _has_copy() -> ColumnElement[bool]:
    """作品有没退役的库存。"""
    return (
        exists()
        .where(GameEdition.title_id == GameTitle.id)
        .where(GameCopy.edition_id == GameEdition.id, GameCopy.status != "RETIRED")
        .correlate(GameTitle)
    )


async def has_copy(session: AsyncSession, title_id: uuid.UUID) -> bool:
    return bool(
        await session.scalar(select(GameTitle.id).where(GameTitle.id == title_id, _has_copy()))
    )


async def _briefs(session: AsyncSession, rows: list[GameTitle]) -> list[TitleBrief]:
    ids = [r.id for r in rows]
    terms = await _terms_by_title(session, ids)
    counts = await available_counts(session, ids)
    on_table = await on_table_counts(session, ids)
    ratings = await rating_summaries(session, ids)
    unlisted = [r.id for r in rows if not r.listed]
    stocked = (
        set(
            await session.scalars(
                select(GameTitle.id).where(GameTitle.id.in_(unlisted), _has_copy())
            )
        )
        if unlisted
        else set()
    )
    out = []
    for r in rows:
        brief = TitleBrief.model_validate(r)
        brief.in_store = r.listed or r.id in stocked
        brief.mechanics = [t.name for t in terms[r.id] if t.kind == MECHANIC]
        brief.staff_tags = [t.name for t in terms[r.id] if t.kind == STAFF_TAG]
        brief.category_ids = [t.id for t in terms[r.id] if t.kind in (CATEGORY, SUBCATEGORY)]
        brief.available_count = counts.get(r.id, 0)
        brief.on_table_count = on_table.get(r.id, 0)
        rating = ratings.get(r.id)
        if rating:
            brief.rating_avg = rating.avg
            brief.rating_count = rating.count
        out.append(brief)
    return out


async def briefs(session: AsyncSession, rows: list[GameTitle]) -> list[TitleBrief]:
    """作品行 → 列表项（GAM 内部其他 service 用）。"""
    return await _briefs(session, rows)


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def search_titles(
    session: AsyncSession,
    *,
    q: str | None = None,
    players: int | None = None,
    max_difficulty: int | None = None,
    max_duration: int | None = None,
    mechanic_ids: list[uuid.UUID] | None = None,
    kind: str | None = None,
    include_unlisted: bool = False,
    include_catalog: bool = False,
    include_upcoming: bool = True,
    limit: int = 500,
) -> list[TitleBrief]:
    """作品搜索与筛选（C-02、后台）。机制多选时要求全部满足；顾客不看即将到店的（S16）。

    include_catalog：连只在资料库的（未上架、也没有库存）一起列，只给后台和新增作品查重用。"""
    stmt = select(GameTitle).where(GameTitle.store_id == current_store_id())
    if q and q.strip():
        like = _like(q.strip())
        stmt = stmt.where(
            or_(
                GameTitle.name.ilike(like),
                GameTitle.code.ilike(like),
                func.array_to_string(GameTitle.aliases, literal(" ")).ilike(like),
            )
        )
    if players:
        stmt = stmt.where(
            GameTitle.min_players <= players,
            GameTitle.max_players >= players,
            GameTitle.skip_players.any(players).is_(False),
        )
    if max_difficulty:
        stmt = stmt.where(GameTitle.difficulty <= max_difficulty)
    if max_duration:
        stmt = stmt.where(GameTitle.duration_min <= max_duration)
    for mid in mechanic_ids or []:
        stmt = stmt.where(
            exists().where(and_(TitleTerm.title_id == GameTitle.id, TitleTerm.term_id == mid))
        )
    if kind:
        stmt = stmt.where(GameTitle.kind == kind)
    if not include_unlisted:
        stmt = stmt.where(GameTitle.listed.is_(True))
    elif not include_catalog:
        stmt = stmt.where(or_(GameTitle.listed.is_(True), _has_copy()))
    if not include_upcoming:
        stmt = stmt.where(GameTitle.arrival_status == ARRIVED)
    rows = list(await session.scalars(stmt.order_by(GameTitle.code).limit(limit)))
    return await _briefs(session, rows)


async def title_names(
    session: AsyncSession, title_ids: list[uuid.UUID], *, listed_only: bool = False
) -> dict[uuid.UUID, str]:
    """作品 ID → 名称（给 RSV 显示"想玩的桌游"）。不存在或（listed_only 时）未上架的不返回。"""
    if not title_ids:
        return {}
    stmt = select(GameTitle.id, GameTitle.name).where(
        GameTitle.id.in_(title_ids), GameTitle.store_id == current_store_id()
    )
    if listed_only:
        stmt = stmt.where(GameTitle.listed.is_(True))
    return {tid: name for tid, name in (await session.execute(stmt)).all()}


async def edition_ref(session: AsyncSession, edition_id: uuid.UUID) -> tuple[str, uuid.UUID] | None:
    """版本 ID → (版本编号, 作品 ID)（RUL 从规则书建库，S24c）。"""
    row = (
        await session.execute(
            select(GameEdition.code, GameEdition.title_id).where(
                GameEdition.store_id == current_store_id(), GameEdition.id == edition_id
            )
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


@dataclass(frozen=True)
class ExpansionEdition:
    id: uuid.UUID
    title_id: uuid.UUID
    name: str  # 扩展的作品名
    edition: str
    language: str


async def expansion_ref(
    session: AsyncSession, edition_id: uuid.UUID, base_title_id: uuid.UUID
) -> tuple[str, uuid.UUID, str] | None:
    """某款桌游的扩展版本 → (版本编号, 扩展的作品 ID, 扩展名)；不是它的扩展时返回空（S29）。"""
    row = (
        await session.execute(
            select(GameEdition.code, GameTitle.id, GameTitle.name)
            .join(GameTitle, GameTitle.id == GameEdition.title_id)
            .where(
                GameEdition.store_id == current_store_id(),
                GameEdition.id == edition_id,
                GameTitle.kind == EXPANSION,
                GameTitle.base_title_id == base_title_id,
            )
        )
    ).one_or_none()
    return (row[0], row[1], row[2]) if row else None


async def expansion_editions(
    session: AsyncSession, base_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[ExpansionEdition]]:
    """这些桌游在店里登记的扩展版本，按基础桌游分组；给建库卡片标资料用（S29）。"""
    out: dict[uuid.UUID, list[ExpansionEdition]] = {}
    for base, *rest in await session.execute(
        select(
            GameTitle.base_title_id,
            GameEdition.id,
            GameTitle.id,
            GameTitle.name,
            GameEdition.name,
            GameEdition.language,
        )
        .join(GameEdition, GameEdition.title_id == GameTitle.id)
        .where(
            GameTitle.store_id == current_store_id(),
            GameTitle.kind == EXPANSION,
            GameTitle.base_title_id.in_(base_ids),
        )
        .order_by(GameEdition.code)
    ):
        out.setdefault(base, []).append(ExpansionEdition(*rest))
    return out


async def edition_by_code(session: AsyncSession, code: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """版本编号（G0001-V01）→ (版本 ID, 作品 ID)（RUL 导入规则知识库，S24a）。"""
    row = (
        await session.execute(
            select(GameEdition.id, GameEdition.title_id).where(
                GameEdition.store_id == current_store_id(), GameEdition.code == code
            )
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


@dataclass(frozen=True)
class PlayerCounts:
    counts: frozenset[int]
    best: tuple[int, ...] = ()


async def player_counts(
    session: AsyncSession, edition_ids: list[uuid.UUID]
) -> dict[uuid.UUID, PlayerCounts]:
    """版本 ID → 支持的人数和最佳人数（RUL 讲解用，S31）。"""
    rows = await session.execute(
        select(GameEdition.id, GameTitle)
        .join(GameTitle, GameEdition.title_id == GameTitle.id)
        .where(GameEdition.id.in_(edition_ids), GameTitle.store_id == current_store_id())
    )
    return {
        i: PlayerCounts(
            frozenset(range(t.min_players, t.max_players + 1)) - frozenset(t.skip_players),
            tuple(t.best_players),
        )
        for i, t in rows.all()
    }


async def title_covers(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str | None]:
    """作品 ID → 封面地址（RUL 选择桌游的列表，S24a）。"""
    rows = await session.execute(
        select(GameTitle.id, GameTitle.cover_url).where(
            GameTitle.id.in_(title_ids), GameTitle.store_id == current_store_id()
        )
    )
    return {tid: url for tid, url in rows.all()}


async def copy_labels(session: AsyncSession, copy_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """库存 ID → "编号 · 作品名"（给 OPS 显示归位、维修工单）。"""
    if not copy_ids:
        return {}
    rows = await session.execute(
        select(Asset.id, Asset.code, GameTitle.name)
        .join(GameCopy, GameCopy.asset_id == Asset.id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(Asset.id.in_(copy_ids))
    )
    return {cid: f"{code} · {name}" for cid, code, name in rows.all()}


async def get_title(
    session: AsyncSession, title_id: uuid.UUID, *, include_unlisted: bool = True
) -> TitleDetail:
    row = await _load_title(session, title_id)
    if not row.listed and not include_unlisted:
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    (brief,) = await _briefs(session, [row])
    base = await session.get(GameTitle, row.base_title_id) if row.base_title_id else None
    exp_stmt = select(GameTitle).where(GameTitle.base_title_id == row.id)
    if not include_unlisted:
        exp_stmt = exp_stmt.where(GameTitle.listed.is_(True))
    expansions = list(await session.scalars(exp_stmt.order_by(GameTitle.code)))
    editions = list(
        await session.scalars(
            select(GameEdition).where(GameEdition.title_id == row.id).order_by(GameEdition.code)
        )
    )
    term_ids = list(
        await session.scalars(select(TitleTerm.term_id).where(TitleTerm.title_id == row.id))
    )
    rating = (await rating_summaries(session, [row.id])).get(row.id) or RatingSummary()
    return TitleDetail(
        **brief.model_dump(),
        rating=rating,
        aliases=list(row.aliases or []),
        rules_summary=row.rules_summary,
        tutorial_links=[TutorialLink.model_validate(x) for x in row.tutorial_links or []],
        term_ids=term_ids,
        version=row.version,
        base=TitleRef.model_validate(base) if base else None,
        expansions=[TitleRef.model_validate(e) for e in expansions],
        editions=[EditionOut.model_validate(e) for e in editions],
        relations=await relations_of(session, [e.id for e in editions]),
    )


# ---------- 版本 ----------


async def _load_edition(
    session: AsyncSession, edition_id: uuid.UUID, *, lock: bool = False
) -> GameEdition:
    row = await session.get(GameEdition, edition_id, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("GAM_EDITION_NOT_FOUND", "版本不存在")
    return row


async def create_edition(session: AsyncSession, data: EditionIn, *, actor: Principal) -> EditionOut:
    title = await _load_title(session, data.title_id)
    await codes.lock(session, current_store_id())
    pattern = codes.edition_re(title.code)
    if data.code:
        codes.check_format(data.code, pattern, codes.edition_code(title.code, 1))
        code = data.code
    else:
        existing = await codes.edition_codes(session, title.id)
        code = codes.edition_code(title.code, codes.max_number(existing, pattern) + 1)
    row = GameEdition(
        id=new_id(),
        store_id=current_store_id(),
        title_id=title.id,
        code=code,
        name=data.name,
        language=data.language,
        publisher=data.publisher,
    )
    session.add(row)
    await _flush_unique(session, f"版本编号 {code} 已存在")
    await session.refresh(row)
    out = EditionOut.model_validate(row)
    await _audit(
        session, actor, "gam.edition.create", "edition", row.id, after=out.model_dump(mode="json")
    )
    return out


async def update_edition(
    session: AsyncSession, edition_id: uuid.UUID, data: EditionUpdate, *, actor: Principal
) -> EditionOut:
    row = await _load_edition(session, edition_id, lock=True)
    if row.version != data.version:
        raise Conflict("GAM_VERSION_CONFLICT", "版本已在别处修改，请刷新后重试")
    before = EditionOut.model_validate(row).model_dump(mode="json")
    row.name, row.language, row.publisher = data.name, data.language, data.publisher
    row.version += 1
    await session.flush()
    out = EditionOut.model_validate(row)
    await _audit(
        session,
        actor,
        "gam.edition.update",
        "edition",
        row.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


# ---------- 版本关系 ----------


async def relations_of(session: AsyncSession, edition_ids: list[uuid.UUID]) -> list[RelationOut]:
    """与这些版本有关的全部关系（无论在哪一端）。"""
    if not edition_ids:
        return []
    src = GameEdition.__table__.alias("src")
    dst = GameEdition.__table__.alias("dst")
    rows = await session.execute(
        select(EditionRelation, src.c.code, dst.c.code)
        .join(src, src.c.id == EditionRelation.from_edition_id)
        .join(dst, dst.c.id == EditionRelation.to_edition_id)
        .where(
            or_(
                EditionRelation.from_edition_id.in_(edition_ids),
                EditionRelation.to_edition_id.in_(edition_ids),
            )
        )
        .order_by(src.c.code, dst.c.code)
    )
    return [
        RelationOut(
            id=rel.id,
            from_edition_id=rel.from_edition_id,
            from_code=fc,
            to_edition_id=rel.to_edition_id,
            to_code=tc,
            kind=rel.kind,  # type: ignore[arg-type]
        )
        for rel, fc, tc in rows.tuples()
    ]


async def _reaches(session: AsyncSession, start: uuid.UUID, target: uuid.UUID, kind: str) -> bool:
    """沿同类关系从 start 出发能否到达 target（递归查询，用于拒绝成环）。"""
    rel = EditionRelation.__table__
    walk = (
        select(rel.c.to_edition_id.label("node"))
        .where(rel.c.from_edition_id == start, rel.c.kind == kind)
        .cte("walk", recursive=True)
    )
    walk = walk.union(
        select(rel.c.to_edition_id).where(rel.c.from_edition_id == walk.c.node, rel.c.kind == kind)
    )
    found = await session.execute(select(literal(1)).where(walk.c.node == target).limit(1))
    return found.first() is not None


async def create_relation(
    session: AsyncSession, data: RelationIn, *, actor: Principal
) -> RelationOut:
    if data.from_edition_id == data.to_edition_id:
        raise AppError("GAM_RELATION_SELF", "版本不能和自己建立关系")
    src = await _load_edition(session, data.from_edition_id)
    dst = await _load_edition(session, data.to_edition_id)
    await codes.lock(session, current_store_id())
    if await _reaches(session, dst.id, src.id, data.kind):
        raise AppError("GAM_RELATION_CYCLE", "这条关系会形成循环（已存在反向关系）")
    row = EditionRelation(id=new_id(), from_edition_id=src.id, to_edition_id=dst.id, kind=data.kind)
    session.add(row)
    await _flush_unique(session, "这条关系已存在")
    out = RelationOut(
        id=row.id,
        from_edition_id=src.id,
        from_code=src.code,
        to_edition_id=dst.id,
        to_code=dst.code,
        kind=data.kind,
    )
    await _audit(
        session, actor, "gam.relation.create", "edition", src.id, after=out.model_dump(mode="json")
    )
    return out


async def delete_relation(
    session: AsyncSession, relation_id: uuid.UUID, *, actor: Principal
) -> None:
    row = await session.get(EditionRelation, relation_id, with_for_update=True)
    if row is None:
        raise NotFound("GAM_RELATION_NOT_FOUND", "关系不存在")
    await _load_edition(session, row.from_edition_id)  # 校验属于本店
    before = {"from": str(row.from_edition_id), "to": str(row.to_edition_id), "kind": row.kind}
    await session.delete(row)
    await session.flush()
    await _audit(
        session, actor, "gam.relation.delete", "edition", row.from_edition_id, before=before
    )
