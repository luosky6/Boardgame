"""集石机制名称 → 本店机制的对照（S28d，GAM-17）：维护、匹配、载入默认。"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.mechanic_defaults import GSTONE_MECHANICS
from app.gam.models import GSTONE, MECHANIC, MechanicAlias, VocabularyTerm
from app.gam.schemas import AliasDefaultsOut, MechanicAliasIn, MechanicAliasOut
from app.plt.service import audit


async def list_aliases(session: AsyncSession) -> list[MechanicAliasOut]:
    rows = await session.scalars(
        select(MechanicAlias)
        .where(MechanicAlias.store_id == current_store_id(), MechanicAlias.source == GSTONE)
        .order_by(MechanicAlias.alias)
    )
    return [MechanicAliasOut.model_validate(r) for r in rows]


async def active_mechanics(session: AsyncSession, names: list[str]) -> dict[str, uuid.UUID]:
    """集石名称 → 机制 ID；没有对照或机制已停用的不返回。"""
    if not names:
        return {}
    rows = await session.execute(
        select(MechanicAlias.alias, MechanicAlias.term_id)
        .join(VocabularyTerm, VocabularyTerm.id == MechanicAlias.term_id)
        .where(
            MechanicAlias.store_id == current_store_id(),
            MechanicAlias.source == GSTONE,
            MechanicAlias.alias.in_(names),
            VocabularyTerm.active.is_(True),
        )
    )
    return {alias: term_id for alias, term_id in rows}


async def add_alias(
    session: AsyncSession, data: MechanicAliasIn, *, actor: Principal
) -> MechanicAliasOut:
    term = await session.get(VocabularyTerm, data.term_id)
    if term is None or term.store_id != current_store_id() or term.kind != MECHANIC:
        raise NotFound("GAM_TERM_NOT_FOUND", "词不存在")
    if not term.active:
        raise AppError("GAM_TERM_INACTIVE", f"这些词已停用，不能再选：{term.name}")
    row = MechanicAlias(
        id=new_id(),
        store_id=current_store_id(),
        source=GSTONE,
        alias=data.alias,
        term_id=term.id,
    )
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError as exc:
        used = await session.scalar(
            select(VocabularyTerm.name)
            .join(MechanicAlias, MechanicAlias.term_id == VocabularyTerm.id)
            .where(
                MechanicAlias.store_id == current_store_id(),
                MechanicAlias.source == GSTONE,
                MechanicAlias.alias == data.alias,
            )
        )
        raise Conflict(
            "GAM_ALIAS_TAKEN",
            f"「{data.alias}」已经对应到「{used}」，要改请先在词表里删除",
            details={"alias": data.alias, "term": used},
        ) from exc
    out = MechanicAliasOut.model_validate(row)
    await audit.record(
        session,
        actor=actor,
        action="gam.mechanic_alias.create",
        target_type="mechanic_alias",
        target_id=str(row.id),
        after=out.model_dump(mode="json") | {"term": term.name},
    )
    return out


async def remove_alias(session: AsyncSession, alias_id: uuid.UUID, *, actor: Principal) -> None:
    row = await session.get(MechanicAlias, alias_id, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("GAM_ALIAS_NOT_FOUND", "这条对照不存在，可能已被删除")
    before = MechanicAliasOut.model_validate(row).model_dump(mode="json")
    await session.delete(row)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.mechanic_alias.delete",
        target_type="mechanic_alias",
        target_id=str(alias_id),
        before=before,
    )


async def load_defaults(session: AsyncSession, *, actor: Principal) -> AliasDefaultsOut:
    """只补缺的集石名称，不覆盖已有的对照；本店词表里没有的机制跳过。"""
    have = {a.alias for a in await list_aliases(session)}
    terms = {
        t.name: t.id
        for t in await session.scalars(
            select(VocabularyTerm).where(
                VocabularyTerm.store_id == current_store_id(), VocabularyTerm.kind == MECHANIC
            )
        )
    }
    missing = {a: name for a, name in GSTONE_MECHANICS.items() if a not in have}
    added = {a: terms[name] for a, name in missing.items() if name in terms}
    for alias, term_id in added.items():
        session.add(
            MechanicAlias(
                id=new_id(),
                store_id=current_store_id(),
                source=GSTONE,
                alias=alias,
                term_id=term_id,
            )
        )
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise Conflict("GAM_ALIAS_CHANGED", "对照刚刚被别人改过，请刷新后重试") from exc
    out = AliasDefaultsOut(
        added=len(added),
        kept=len(GSTONE_MECHANICS) - len(missing),
        skipped=len(missing) - len(added),
    )
    if added:
        await audit.record(
            session,
            actor=actor,
            action="gam.mechanic_alias.load_defaults",
            target_type="mechanic_alias",
            target_id="defaults",
            after={"added": sorted(added)},
        )
    return out
