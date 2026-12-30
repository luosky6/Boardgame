"""默认分类（S54）：补上缺的大类和机制，给还没标过的作品标上集石的官方分类。"""

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.store import current_store_id
from app.gam.category_defaults import CATEGORIES, COOP, GAMES, MECHANICS
from app.gam.models import CATEGORY, MECHANIC, GameTitle, TitleTerm, VocabularyTerm
from app.gam.schemas import CategoryDefaultsOut, TermIn
from app.gam.service.catalog import create_term
from app.plt.service import audit


async def load_defaults(session: AsyncSession, *, actor: Principal) -> CategoryDefaultsOut:
    """只补缺：已有的词不改。大类和机制分开看，店长标过的那一项不动；停用的词不标。

    以前导入时只会自动标「合作」，所以机制只有「合作」的也算没标过。"""
    store = current_store_id()
    # 两个人同时点时排队，免得重复标注
    lock = func.hashtextextended(f"gam.category_defaults:{store}", 0)
    await session.execute(select(func.pg_advisory_xact_lock(lock)))
    kinds = (CATEGORY, MECHANIC)
    terms: dict[tuple[str, str], tuple[uuid.UUID, bool]] = {
        (t.kind, t.name): (t.id, t.active)
        for t in await session.scalars(
            select(VocabularyTerm).where(
                VocabularyTerm.store_id == store, VocabularyTerm.kind.in_(kinds)
            )
        )
    }
    added = 0
    wanted = [(CATEGORY, i, n) for i, n in enumerate(CATEGORIES)]
    wanted += [(MECHANIC, i, n) for i, n in enumerate(MECHANICS)]
    for kind, sort, name in wanted:
        if (kind, name) not in terms:
            data = TermIn(kind=kind, name=name, sort=sort)  # type: ignore[arg-type]
            new = await create_term(session, data, actor=actor)
            terms[kind, name] = (new.id, True)
            added += 1

    titles = list(
        await session.scalars(
            select(GameTitle)
            .where(GameTitle.store_id == store, GameTitle.name.in_(GAMES))
            .order_by(GameTitle.id)
            .with_for_update()
        )
    )
    # 锁住作品后再查标过什么：店长可能刚刚保存
    have: dict[tuple[uuid.UUID, str], set[str]] = defaultdict(set)
    rows = await session.execute(
        select(TitleTerm.title_id, VocabularyTerm.kind, VocabularyTerm.name)
        .join(VocabularyTerm, VocabularyTerm.id == TitleTerm.term_id)
        .where(TitleTerm.title_id.in_([t.id for t in titles]), VocabularyTerm.kind.in_(kinds))
    )
    for title_id, kind, name in rows:
        have[title_id, kind].add(name)
    done = []
    for title in titles:
        categories, mechanics = GAMES[title.name]
        names: list[tuple[str, str]] = []
        if not have[title.id, CATEGORY]:
            names += [(CATEGORY, n) for n in categories]
        if have[title.id, MECHANIC] <= {COOP}:
            names += [(MECHANIC, n) for n in mechanics if n not in have[title.id, MECHANIC]]
        ids = [terms[key][0] for key in names if terms[key][1]]
        if not ids:
            continue
        title.version += 1  # 正在编辑的表单要先刷新，免得把分类冲掉
        session.add_all(TitleTerm(title_id=title.id, term_id=i) for i in ids)
        done.append(title.code)
    await session.flush()
    out = CategoryDefaultsOut(added=added, classified=len(done))
    if added or done:
        await audit.record(
            session,
            actor=actor,
            action="gam.category.load_defaults",
            target_type="term",
            target_id="categories",
            after=out.model_dump() | {"titles": done},
        )
    return out
