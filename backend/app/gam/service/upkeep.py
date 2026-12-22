"""配件清单与维修档案（S6，GAM-08）。

维修记录只追加和编辑，不删除。送修时自动开一条，离开维修时自动结束（由 copies.change_status 调用）。
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import RETIRED, Asset, ComponentManifest, GameCopy, MaintenanceRecord
from app.gam.schemas import (
    MaintenanceIn,
    MaintenanceOut,
    MaintenanceUpdate,
    ManifestIn,
    ManifestItem,
    ManifestOut,
)
from app.plt.service import audit, dicts


async def _copy(session: AsyncSession, copy_id: uuid.UUID, *, lock: bool = False) -> GameCopy:
    stmt = (
        select(GameCopy)
        .join(Asset, Asset.id == GameCopy.asset_id)
        .where(GameCopy.asset_id == copy_id, Asset.store_id == current_store_id())
    )
    if lock:
        stmt = stmt.with_for_update(of=GameCopy)
    copy = await session.scalar(stmt)
    if copy is None:
        raise NotFound("GAM_COPY_NOT_FOUND", "库存不存在")
    return copy


# ---------- 配件清单 ----------


async def set_manifest(
    session: AsyncSession, copy_id: uuid.UUID, data: ManifestIn, *, actor: Principal
) -> ManifestOut:
    await _copy(session, copy_id, lock=True)
    row = await session.get(ComponentManifest, copy_id, with_for_update=True)
    current = row.version if row else 0
    if data.version != current:
        raise Conflict("GAM_VERSION_CONFLICT", "配件清单已在别处修改，请刷新后重试")
    items = [i.model_dump() for i in data.items]
    now = clock.now()
    before = row.items if row else None
    if row is None:
        row = ComponentManifest(copy_id=copy_id, items=items, version=1, updated_at=now)
        session.add(row)
    else:
        row.items, row.version, row.updated_at = items, row.version + 1, now
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.copy.manifest",
        target_type="copy",
        target_id=copy_id,
        before={"items": before} if before is not None else None,
        after={"items": items},
    )
    return ManifestOut(
        items=[ManifestItem.model_validate(i) for i in row.items],
        version=row.version,
        updated_at=row.updated_at,
    )


# ---------- 维修档案 ----------


async def add_record(
    session: AsyncSession, copy_id: uuid.UUID, data: MaintenanceIn, *, actor: Principal
) -> MaintenanceOut:
    copy = await _copy(session, copy_id)
    if copy.status == RETIRED:
        raise Conflict("GAM_COPY_RETIRED", "已退役的库存不能新增维修记录")
    await dicts.ensure_active(session, "gam.maintenance_kind", data.kind)
    rec = MaintenanceRecord(
        id=new_id(),
        copy_id=copy_id,
        kind=data.kind,
        description=data.description,
        cost_fen=data.cost_fen,
        opened_at=clock.now(),
        opened_by=actor.actor_id,
    )
    session.add(rec)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.maintenance.create",
        target_type="copy",
        target_id=copy_id,
        after={"record_id": str(rec.id), "kind": rec.kind, "cost_fen": rec.cost_fen},
    )
    return MaintenanceOut.model_validate(rec)


async def update_record(
    session: AsyncSession, record_id: uuid.UUID, data: MaintenanceUpdate, *, actor: Principal
) -> MaintenanceOut:
    rec = await session.get(MaintenanceRecord, record_id, with_for_update=True)
    if rec is None:
        raise NotFound("GAM_MAINTENANCE_NOT_FOUND", "维修记录不存在")
    await _copy(session, rec.copy_id)  # 校验属于本店
    before = {
        "description": rec.description,
        "cost_fen": rec.cost_fen,
        "closed": bool(rec.closed_at),
    }
    if data.description is not None:
        rec.description = data.description
    if "cost_fen" in data.model_fields_set:
        rec.cost_fen = data.cost_fen
    if data.close and rec.closed_at is None:
        rec.closed_at, rec.closed_by = clock.now(), actor.actor_id
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.maintenance.update",
        target_type="copy",
        target_id=rec.copy_id,
        before=before,
        after={
            "description": rec.description,
            "cost_fen": rec.cost_fen,
            "closed": bool(rec.closed_at),
        },
    )
    return MaintenanceOut.model_validate(rec)


async def open_auto(
    session: AsyncSession, copy_id: uuid.UUID, description: str, *, actor: Principal, now: datetime
) -> None:
    """送修时自动开一条维修记录（S6 §4.5）。"""
    session.add(
        MaintenanceRecord(
            id=new_id(),
            copy_id=copy_id,
            kind="REPAIR",
            description=description[:500],
            opened_at=now,
            opened_by=actor.actor_id,
        )
    )
    await session.flush()


async def close_open(
    session: AsyncSession, copy_id: uuid.UUID, *, actor: Principal, now: datetime
) -> None:
    """离开维修（上架或退役）时结束所有未结束的记录。"""
    rows = await session.scalars(
        select(MaintenanceRecord).where(
            MaintenanceRecord.copy_id == copy_id, MaintenanceRecord.closed_at.is_(None)
        )
    )
    for rec in rows:
        rec.closed_at, rec.closed_by = now, actor.actor_id
    await session.flush()
