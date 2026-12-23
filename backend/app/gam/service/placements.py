"""在桌登记、改桌、归位，桌位释放转待归位（S6，GAM-05/06；core-flow R20、R25~R30）。

依赖方向 GAM → SES：用 SES 公开接口锁住目标桌的 OPEN 会话（与释放互斥）、查顾客所在的桌。
SES 不导入 GAM；桌位释放通过 `TABLE_RELEASED` 事件通知这里（hooks.py 订阅）。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden
from app.core.ids import new_id
from app.core.reasons import Reason, reason_items
from app.core.store import current_store_id
from app.gam.models import (
    BY_STAFF,
    BY_USER,
    COMPATIBLE_WITH,
    END_CORRECTED,
    END_MOVED,
    END_RESHELVED,
    END_TABLE_RELEASED,
    EXPANSION,
    ON_SHELF,
    ON_TABLE,
    REQUIRES,
    SHELF,
    TABLE,
    TO_RESHELVE,
    Asset,
    EditionRelation,
    GameCopy,
    GameEdition,
    GameTitle,
    TablePlacement,
)
from app.gam.schemas import (
    MyPlacementOut,
    MyTableGames,
    PlaceIn,
    PlacementOut,
    PlaceOut,
    ReshelveIn,
    ReshelveOut,
)
from app.gam.service.copies import (
    _load,
    _out,
    end_open_placement,
    move_location,
    placement_outs,
    shelf_codes,
    with_tables,
)
from app.plt.service import audit, dicts, events
from app.ses import service as ses_service

PLACEABLE = (ON_SHELF, TO_RESHELVE, ON_TABLE)
SYSTEM = Principal(actor_type="SYSTEM", actor_id="gam.placement")


def _copy_refs(copy_id: uuid.UUID) -> dict[str, Any]:
    return {"entity_refs": {"copy_id": str(copy_id)}, "entity_key": f"copy:{copy_id}"}


# ---------- 登记在桌 / 改桌 ----------


async def _resolve_table(
    session: AsyncSession, data: PlaceIn, actor: Principal
) -> tuple[uuid.UUID, str]:
    """返回 (目标桌, 登记人类型)。店员可登记到任何桌；顾客只能登记到自己玩家所在的桌。"""
    if actor.has("gam.placement.manage"):
        if data.table_id is not None:
            return data.table_id, BY_STAFF
    if actor.user_id is None:
        raise Forbidden("GAM_NOT_AT_TABLE", "请选择要登记到的桌")
    seat = await ses_service.get_active_seat(session, actor.user_id)
    if seat is None:
        raise Forbidden("GAM_NOT_AT_TABLE", "你当前没有在计时，请先让店员登记入桌")
    if data.table_id is not None and data.table_id != seat.table_id:
        raise Forbidden("GAM_NOT_AT_TABLE", "只能登记到你自己所在的桌")
    by = BY_STAFF if actor.has("gam.placement.manage") else BY_USER
    return seat.table_id, by


async def _compat_warnings(
    session: AsyncSession, edition: GameEdition, title: GameTitle, table_id: uuid.UUID
) -> list[str]:
    """扩展登记到没有基础版（或兼容版本）的桌：只提示，不拒绝（AC-09）。"""
    if title.kind != EXPANSION:
        return []
    on_table = (
        await session.execute(
            select(GameEdition.id, GameEdition.title_id)
            .join(GameCopy, GameCopy.edition_id == GameEdition.id)
            .join(TablePlacement, TablePlacement.copy_id == GameCopy.asset_id)
            .where(TablePlacement.table_id == table_id, TablePlacement.ended_at.is_(None))
        )
    ).all()
    edition_ids = {e for e, _ in on_table}
    title_ids = {t for _, t in on_table}
    if title.base_title_id is not None and title.base_title_id in title_ids:
        return []
    related = (
        await session.execute(
            select(EditionRelation.from_edition_id, EditionRelation.to_edition_id).where(
                EditionRelation.kind.in_((REQUIRES, COMPATIBLE_WITH)),
                or_(
                    EditionRelation.from_edition_id == edition.id,
                    EditionRelation.to_edition_id == edition.id,
                ),
            )
        )
    ).all()
    partners = {b if a == edition.id else a for a, b in related}
    if partners & edition_ids:
        return []
    base_name = None
    if title.base_title_id is not None:
        base = await session.get(GameTitle, title.base_title_id)
        base_name = base.name if base else None
    if base_name:
        return [
            Reason(
                f"这是《{base_name}》的扩展，本桌还没有登记基础版",
                "EXPANSION_NO_BASE",
                base=base_name,
            )
        ]
    return [Reason("这是扩展，本桌还没有登记可以搭配的基础版", "EXPANSION_NO_PARTNER")]


async def place(
    session: AsyncSession, copy_id: uuid.UUID, data: PlaceIn, *, actor: Principal
) -> PlaceOut:
    """登记在桌或改桌（S6 §4.1）。已在目标桌时幂等返回。"""
    table_id, by = await _resolve_table(session, data, actor)
    ts_id = await ses_service.lock_open_session(session, table_id)
    if ts_id is None:
        raise Conflict("GAM_TABLE_NOT_OPEN", "这张桌还没有开台，不能登记桌游")
    copy, asset, edition, title = await _load(session, copy_id, lock=True)
    if copy.status not in PLACEABLE:
        status = await dicts.label(session, "gam.copy_status", copy.status)
        raise Conflict(
            "GAM_COPY_NOT_PLACEABLE",
            f"这盒{status}，不能登记在桌",
            details={"status": copy.status},
        )
    now = clock.now()
    old_status = copy.status
    current = None
    if copy.status == ON_TABLE:
        current = await session.scalar(
            select(TablePlacement)
            .where(TablePlacement.copy_id == asset.id, TablePlacement.ended_at.is_(None))
            .with_for_update()
        )
        if current is not None and current.table_session_id == ts_id:
            shelves = await shelf_codes(session)
            (out,) = await with_tables(session, [_out(copy, asset, edition, title, shelves)])
            return PlaceOut(item=out, warnings=[], changed=False)
        if current is not None:
            current.ended_at = now
            current.end_reason = END_CORRECTED if data.correct else END_MOVED
    session.add(
        TablePlacement(
            id=new_id(),
            store_id=current_store_id(),
            copy_id=asset.id,
            table_session_id=ts_id,
            table_id=table_id,
            placed_at=now,
            placed_by_type=by,
            placed_by_id=actor.actor_id,
        )
    )
    copy.status = ON_TABLE
    copy.version += 1
    await session.flush()
    await move_location(session, asset.id, now, location_type=TABLE, location_id=table_id)
    source = "USER_REPORTED" if by == BY_USER else "STAFF_REPORTED"
    if current is not None:
        reason = END_CORRECTED if data.correct else END_MOVED
        await events.publish(
            session,
            "GAME_MOVED",
            {
                "copy_id": str(asset.id),
                "from_table_id": str(current.table_id),
                "to_table_id": str(table_id),
                "reason": reason,
            },
            actor=actor,
            source_type=source,
            **_copy_refs(asset.id),
        )
    else:
        await events.publish(
            session,
            "GAME_PLACED",
            {
                "copy_id": str(asset.id),
                "table_session_id": str(ts_id),
                "table_id": str(table_id),
                "from_status": old_status,
                "placed_by_type": by,
            },
            actor=actor,
            source_type=source,
            **_copy_refs(asset.id),
        )
    if by == BY_STAFF:
        await audit.record(
            session,
            actor=actor,
            action="gam.copy.place",
            target_type="copy",
            target_id=asset.id,
            before={
                "status": old_status,
                "table_id": str(current.table_id) if current is not None else None,
            },
            after={"status": ON_TABLE, "table_id": str(table_id)},
            reason="修正桌号" if data.correct and current is not None else None,
        )
    warnings = await _compat_warnings(session, edition, title, table_id)
    shelves = await shelf_codes(session)
    (out,) = await with_tables(session, [_out(copy, asset, edition, title, shelves)])
    return PlaceOut(item=out, warnings=warnings, warning_items=reason_items(warnings), changed=True)


# ---------- 归位（R30：只有店员） ----------


async def reshelve(session: AsyncSession, data: ReshelveIn, *, actor: Principal) -> ReshelveOut:
    """批量归位：在桌、待归位 → 在架；已在架的跳过；其他状态整批拒绝（S6 §4.3）。"""
    ids = sorted(set(data.copy_ids))
    loaded = [await _load(session, i, lock=True) for i in ids]
    bad = [a.code for c, a, _, _ in loaded if c.status not in (ON_SHELF, ON_TABLE, TO_RESHELVE)]
    if bad:
        raise Conflict(
            "GAM_COPY_NOT_RESHELVABLE",
            f"这些库存不在桌上，不能归位：{', '.join(bad)}",
            details={"codes": bad},
        )
    now = clock.now()
    n = 0
    for copy, asset, _, _ in loaded:
        if copy.status == ON_SHELF:
            continue
        old = copy.status
        await end_open_placement(session, asset.id, END_RESHELVED, now)
        await move_location(
            session,
            asset.id,
            now,
            location_type=SHELF if copy.home_shelf_zone_id else None,
            location_id=copy.home_shelf_zone_id,
        )
        copy.status = ON_SHELF
        copy.version += 1
        n += 1
        await session.flush()
        await audit.record(
            session,
            actor=actor,
            action="gam.copy.reshelve",
            target_type="copy",
            target_id=asset.id,
            before={"status": old},
            after={"status": ON_SHELF},
        )
        await events.publish(
            session,
            "GAME_RESHELVED",
            {
                "copy_id": str(asset.id),
                "shelf_zone_id": str(copy.home_shelf_zone_id) if copy.home_shelf_zone_id else None,
            },
            actor=actor,
            source_type="STAFF_REPORTED",
            **_copy_refs(asset.id),
        )
    return ReshelveOut(reshelved=n)


# ---------- 桌位释放（订阅 TABLE_RELEASED） ----------


async def on_table_released(
    session: AsyncSession,
    table_session_id: uuid.UUID,
    moved_to_table_id: uuid.UUID | None,
) -> None:
    """释放时仍在桌上的：整桌换桌则随桌移动，否则转待归位（S6 §4.2）。幂等。"""
    copy_ids = list(
        await session.scalars(
            select(TablePlacement.copy_id)
            .where(
                TablePlacement.table_session_id == table_session_id,
                TablePlacement.ended_at.is_(None),
            )
            .order_by(TablePlacement.copy_id)
        )
    )
    if not copy_ids:
        return
    target_ts = (
        await ses_service.lock_open_session(session, moved_to_table_id)
        if moved_to_table_id is not None
        else None
    )
    now = clock.now()
    for copy_id in copy_ids:
        copy, asset, _, _ = await _load(session, copy_id, lock=True)
        row = await session.scalar(
            select(TablePlacement)
            .where(TablePlacement.copy_id == copy_id, TablePlacement.ended_at.is_(None))
            .with_for_update()
        )
        if row is None or row.table_session_id != table_session_id:
            continue  # 期间已被改桌或归位
        if target_ts is not None and moved_to_table_id is not None:
            await _follow(session, copy, row, target_ts, moved_to_table_id, now)
            continue
        row.ended_at, row.end_reason = now, END_TABLE_RELEASED
        copy.status = TO_RESHELVE
        copy.version += 1
        await session.flush()
        await events.publish(
            session,
            "GAME_TO_RESHELVE",
            {"copy_id": str(asset.id), "table_id": str(row.table_id)},
            actor=SYSTEM,
            **_copy_refs(asset.id),
        )


async def _follow(
    session: AsyncSession,
    copy: GameCopy,
    row: TablePlacement,
    target_ts: uuid.UUID,
    target_table: uuid.UUID,
    now: datetime,
) -> None:
    row.ended_at, row.end_reason = now, END_MOVED
    session.add(
        TablePlacement(
            id=new_id(),
            store_id=row.store_id,
            copy_id=copy.asset_id,
            table_session_id=target_ts,
            table_id=target_table,
            placed_at=now,
            placed_by_type=row.placed_by_type,
            placed_by_id=row.placed_by_id,
        )
    )
    copy.version += 1
    await session.flush()
    await move_location(session, copy.asset_id, now, location_type=TABLE, location_id=target_table)
    await events.publish(
        session,
        "GAME_MOVED",
        {
            "copy_id": str(copy.asset_id),
            "from_table_id": str(row.table_id),
            "to_table_id": str(target_table),
            "reason": END_MOVED,
        },
        actor=SYSTEM,
        **_copy_refs(copy.asset_id),
    )


# ---------- 查询 ----------


async def list_placements(
    session: AsyncSession, *, table_id: uuid.UUID | None = None
) -> list[PlacementOut]:
    """当前所有在桌记录（店员；S-03、桌况）。"""
    stmt = (
        select(TablePlacement)
        .where(TablePlacement.store_id == current_store_id(), TablePlacement.ended_at.is_(None))
        .order_by(TablePlacement.placed_at)
    )
    if table_id is not None:
        stmt = stmt.where(TablePlacement.table_id == table_id)
    return await placement_outs(session, list(await session.scalars(stmt)))


async def expansions_on_table(
    session: AsyncSession, table_id: uuid.UUID, base_title_id: uuid.UUID
) -> dict[uuid.UUID, str]:
    """这张桌上某款桌游的扩展：版本 ID → 扩展名（RUL 回答规则时用，S29）。"""
    rows = await session.execute(
        select(GameEdition.id, GameTitle.name)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .join(TablePlacement, TablePlacement.copy_id == GameCopy.asset_id)
        .where(
            TablePlacement.store_id == current_store_id(),
            TablePlacement.table_id == table_id,
            TablePlacement.ended_at.is_(None),
            GameTitle.kind == EXPANSION,
            GameTitle.base_title_id == base_title_id,
        )
    )
    return {edition_id: name for edition_id, name in rows}


async def my_placements(session: AsyncSession, *, principal: Principal) -> MyTableGames:
    """顾客本人所在桌的在桌桌游；不含登记人（SES-12）。"""
    if principal.user_id is None:
        return MyTableGames(table_id=None, table_code=None, games=[])
    seat = await ses_service.get_active_seat(session, principal.user_id)
    if seat is None:
        return MyTableGames(table_id=None, table_code=None, games=[])
    rows = await list_placements(session, table_id=seat.table_id)
    return MyTableGames(
        table_id=seat.table_id,
        table_code=seat.table_code,
        games=[
            MyPlacementOut(
                copy_id=p.copy_id,
                copy_code=p.copy_code,
                title_id=p.title_id,
                title_name=p.title_name,
                edition_name=p.edition_name,
                placed_at=p.placed_at,
            )
            for p in rows
        ],
    )


async def to_reshelve_count(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(GameCopy)
            .join(Asset, Asset.id == GameCopy.asset_id)
            .where(Asset.store_id == current_store_id(), GameCopy.status == TO_RESHELVE)
        )
        or 0
    )
