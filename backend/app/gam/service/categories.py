"""默认分类（S54）：补上缺的大类和细分，给还没有分类的作品归类。"""

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.store import current_store_id
from app.gam.category_defaults import CATEGORIES
from app.gam.models import CATEGORY, SUBCATEGORY, GameTitle, TitleTerm, VocabularyTerm
from app.gam.schemas import CategoryDefaultsOut, TermIn
from app.gam.service.catalog import create_term
from app.plt.service import audit


async def load_defaults(session: AsyncSession, *, actor: Principal) -> CategoryDefaultsOut:
    """只补缺：已有的词不改；已经有任何分类的作品不动。"""
    store = current_store_id()
    # 两个人同时点时排队，免得重复归类
    lock = func.hashtextextended(f"gam.category_defaults:{store}", 0)
    await session.execute(select(func.pg_advisory_xact_lock(lock)))
    kinds = (CATEGORY, SUBCATEGORY)
    terms = {
        (t.kind, t.name): t
        for t in await session.scalars(
            select(VocabularyTerm).where(
                VocabularyTerm.store_id == store, VocabularyTerm.kind.in_(kinds)
            )
        )
    }
    added = 0
    active = {t.id: t.active for t in terms.values()}
    by_title: dict[str, set[uuid.UUID]] = defaultdict(set)
    for i, (category, subs) in enumerate(CATEGORIES.items()):
        row = terms.get((CATEGORY, category))
        if row:
            parent = row.id
        else:
            new = await create_term(
                session, TermIn(kind="CATEGORY", name=category, sort=i), actor=actor
            )
            parent, added = new.id, added + 1
            active[parent] = True
        for j, (sub, names) in enumerate(subs.items()):
            have = terms.get((SUBCATEGORY, sub))
            if have:
                # 店长把同名细分建在了别的大类下：以店长的为准，按它的大类归
                owner, sub_id = have.parent_id or parent, have.id
            elif active[parent]:
                new = await create_term(
                    session,
                    TermIn(kind="SUBCATEGORY", name=sub, sort=j, parent_id=parent),
                    actor=actor,
                )
                owner, sub_id, added = parent, new.id, added + 1
                active[sub_id] = True
            else:
                continue
            if active[owner]:  # 细分停用时仍归到大类
                for name in names:
                    by_title[name] |= {owner, sub_id} if active[sub_id] else {owner}

    titles = list(
        await session.scalars(
            select(GameTitle)
            .where(GameTitle.store_id == store, GameTitle.name.in_(by_title))
            .order_by(GameTitle.id)
            .with_for_update()
        )
    )
    # 锁住作品后再查哪些已有分类：店长可能刚刚保存
    done = set(
        await session.scalars(
            select(TitleTerm.title_id)
            .join(VocabularyTerm, VocabularyTerm.id == TitleTerm.term_id)
            .where(TitleTerm.title_id.in_([t.id for t in titles]), VocabularyTerm.kind.in_(kinds))
        )
    )
    titles = [t for t in titles if t.id not in done]
    for title in titles:
        title.version += 1  # 正在编辑的表单要先刷新，免得把分类冲掉
        for term_id in by_title[title.name]:
            session.add(TitleTerm(title_id=title.id, term_id=term_id))
    await session.flush()
    out_ = CategoryDefaultsOut(added=added, classified=len(titles))
    if added or titles:
        await audit.record(
            session,
            actor=actor,
            action="gam.category.load_defaults",
            target_type="term",
            target_id="categories",
            after=out_.model_dump() | {"titles": [t.code for t in titles]},
        )
    return out_
