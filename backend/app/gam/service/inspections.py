"""配件检查任务（GAM-09，S13c spec §3）。需求状态 ？：触发条件和频率都是可配置占位。

- 定时扫描只看在架库存：自上次检查以来在桌登记次数 ≥ every_uses，或距上次检查（没检查过按入库）
  超过 every_days，就生成一条；同一盒同时只有一条未完成任务（部分唯一索引）。
- 完成：缺件 / 损坏 → 经 `copies.change_status` 送修（自动开维修记录、写审计和事件）。
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import (
    INSPECT_CANCELLED,
    INSPECT_DONE,
    INSPECT_OPEN,
    INSPECTION,
    MAINTENANCE,
    ON_SHELF,
    Asset,
    ComponentManifest,
    GameCopy,
    GameEdition,
    GameTitle,
    InspectionTask,
    TablePlacement,
)
from app.gam.schemas import (
    CopyStatusIn,
    InspectionCancelIn,
    InspectionCompleteIn,
    InspectionOut,
    InspectionSettings,
    ManifestItem,
)
from app.gam.service import copies
from app.plt.service import audit, config, dicts

SETTINGS_KEY = "gam.inspection"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="gam.inspection")
LIST_MAX = 200


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> InspectionSettings:
    value = await config.get(session, SETTINGS_KEY)
    return InspectionSettings.model_validate(value) if value else InspectionSettings()


async def put_settings(
    session: AsyncSession, data: InspectionSettings, *, actor: Principal
) -> InspectionSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="gam.inspection.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        InspectionSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 统计 ----------


async def _last_checked(
    session: AsyncSession, copy_ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, datetime]:
    stmt = (
        select(InspectionTask.copy_id, func.max(InspectionTask.closed_at))
        .where(InspectionTask.status == INSPECT_DONE)
        .group_by(InspectionTask.copy_id)
    )
    if copy_ids is not None:
        stmt = stmt.where(InspectionTask.copy_id.in_(copy_ids))
    return dict((await session.execute(stmt)).all())  # type: ignore[arg-type]


async def uses_since(session: AsyncSession, copy_id: uuid.UUID) -> int:
    last = (await _last_checked(session, [copy_id])).get(copy_id)
    stmt = select(func.count()).where(TablePlacement.copy_id == copy_id)
    if last is not None:
        stmt = stmt.where(TablePlacement.placed_at > last)
    return await session.scalar(stmt) or 0


# ---------- 生成 ----------


async def _create(
    session: AsyncSession, copy_id: uuid.UUID, reason: str, uses: int, *, actor: Principal
) -> uuid.UUID | None:
    return await session.scalar(
        insert(InspectionTask)
        .values(
            id=new_id(),
            store_id=current_store_id(),
            copy_id=copy_id,
            reason=reason,
            status=INSPECT_OPEN,
            uses_at_create=uses,
            created_at=clock.now(),
            created_by=actor.actor_id,
            missing=[],
        )
        .on_conflict_do_nothing(
            index_elements=["copy_id"], index_where=InspectionTask.status == INSPECT_OPEN
        )
        .returning(InspectionTask.id)
    )


async def sweep(session: AsyncSession) -> int:
    """定时扫描：返回本次生成的任务数。"""
    s = await get_settings(session)
    if not s.enabled or (s.every_uses == 0 and s.every_days == 0):
        return 0
    store = current_store_id()
    open_n = await session.scalar(
        select(func.count()).where(
            InspectionTask.store_id == store, InspectionTask.status == INSPECT_OPEN
        )
    )
    room = s.max_open - (open_n or 0)
    if room <= 0:
        return 0
    now = clock.now()
    busy = select(InspectionTask.copy_id).where(InspectionTask.status == INSPECT_OPEN)
    shelf = list(
        (
            await session.execute(
                select(GameCopy.asset_id, Asset.created_at)
                .join(Asset, Asset.id == GameCopy.asset_id)
                .where(
                    Asset.store_id == store,
                    GameCopy.status == ON_SHELF,
                    GameCopy.asset_id.not_in(busy),
                )
            )
        ).all()
    )
    if not shelf:
        return 0
    last = await _last_checked(session, [c for c, _ in shelf])
    uses: dict[uuid.UUID, int] = {}
    if s.every_uses:
        placed = await session.execute(
            select(TablePlacement.copy_id, TablePlacement.placed_at).where(
                TablePlacement.copy_id.in_([c for c, _ in shelf])
            )
        )
        for cid, at in placed.all():
            if cid not in last or at > last[cid]:
                uses[cid] = uses.get(cid, 0) + 1
    due: list[tuple[int, uuid.UUID, str]] = []
    for cid, created in shelf:
        n = uses.get(cid, 0)
        if s.every_uses and n >= s.every_uses:
            due.append((n, cid, "USAGE"))
        elif s.every_days and now - last.get(cid, created) >= timedelta(days=s.every_days):
            due.append((n, cid, "AGE"))
    due.sort(key=lambda x: -x[0])
    made = 0
    for n, cid, reason in due[:room]:
        if await _create(session, cid, reason, n, actor=SYSTEM):
            made += 1
    return made


async def create_manual(
    session: AsyncSession, copy_id: uuid.UUID, *, actor: Principal
) -> InspectionOut:
    await copies.get_copy(session, copy_id)  # 404
    tid = await _create(session, copy_id, "MANUAL", await uses_since(session, copy_id), actor=actor)
    if tid is None:
        raise Conflict("GAM_INSPECTION_OPEN", "这盒已有未完成的配件检查")
    await audit.record(
        session,
        actor=actor,
        action="gam.inspection.create",
        target_type="copy",
        target_id=copy_id,
        after={"task_id": str(tid)},
    )
    (out,) = await _outs(session, [tid])
    return out


# ---------- 完成、取消 ----------


async def _task(session: AsyncSession, task_id: uuid.UUID) -> InspectionTask:
    t = await session.scalar(
        select(InspectionTask)
        .where(InspectionTask.id == task_id, InspectionTask.store_id == current_store_id())
        .with_for_update()
    )
    if t is None:
        raise NotFound("GAM_INSPECTION_NOT_FOUND", "检查任务不存在")
    if t.status != INSPECT_OPEN:
        raise Conflict("GAM_INSPECTION_DONE", "这条检查任务已经结束")
    return t


async def complete(
    session: AsyncSession, task_id: uuid.UUID, data: InspectionCompleteIn, *, actor: Principal
) -> InspectionOut:
    t = await _task(session, task_id)
    detail = await copies.get_copy(session, t.copy_id)
    if detail.status not in (ON_SHELF, INSPECTION):
        raise Conflict(
            "GAM_INSPECTION_COPY_BUSY",
            "这盒现在不在货架上，回到货架后再检查",
            details={"status": detail.status},
        )
    now = clock.now()
    note = (data.note or "").strip() or None
    t.status, t.result, t.note, t.missing = INSPECT_DONE, data.result, note, list(data.missing)
    t.closed_at, t.closed_by = now, actor.actor_id
    await session.flush()
    if data.result != "OK":
        missing = f"（缺：{'、'.join(data.missing)}）" if data.missing else ""
        result = await dicts.label(session, "gam.condition", data.result)
        reason = f"配件检查{result}：{note or ''}{missing}"[:200]
        await copies.change_status(
            session,
            t.copy_id,
            CopyStatusIn(status=MAINTENANCE, reason=reason, version=detail.version),
            actor=actor,
        )
    elif detail.status == INSPECTION:
        await copies.change_status(
            session,
            t.copy_id,
            CopyStatusIn(status=ON_SHELF, reason="配件检查完好", version=detail.version),
            actor=actor,
        )
    await audit.record(
        session,
        actor=actor,
        action="gam.inspection.complete",
        target_type="copy",
        target_id=t.copy_id,
        after={"task_id": str(t.id), "result": data.result, "missing": list(data.missing)},
        reason=note,
    )
    (out,) = await _outs(session, [t.id])
    return out


async def cancel(
    session: AsyncSession, task_id: uuid.UUID, data: InspectionCancelIn, *, actor: Principal
) -> InspectionOut:
    t = await _task(session, task_id)
    t.status, t.note = INSPECT_CANCELLED, data.reason
    t.closed_at, t.closed_by = clock.now(), actor.actor_id
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.inspection.cancel",
        target_type="copy",
        target_id=t.copy_id,
        after={"task_id": str(t.id)},
        reason=data.reason,
    )
    (out,) = await _outs(session, [t.id])
    return out


# ---------- 查询 ----------


async def _outs(session: AsyncSession, task_ids: list[uuid.UUID]) -> list[InspectionOut]:
    if not task_ids:
        return []
    rows = list(
        (
            await session.execute(
                select(InspectionTask, Asset.code, GameTitle.name, GameCopy)
                .join(GameCopy, GameCopy.asset_id == InspectionTask.copy_id)
                .join(Asset, Asset.id == GameCopy.asset_id)
                .join(GameEdition, GameEdition.id == GameCopy.edition_id)
                .join(GameTitle, GameTitle.id == GameEdition.title_id)
                .where(InspectionTask.id.in_(task_ids))
                .order_by(InspectionTask.created_at.desc())
            )
        ).all()
    )
    manifests = {
        m.copy_id: m.items
        for m in await session.scalars(
            select(ComponentManifest).where(
                ComponentManifest.copy_id.in_([t.copy_id for t, *_ in rows])
            )
        )
    }
    shelves = await copies.shelf_codes(session)
    return [
        InspectionOut(
            id=t.id,
            copy_id=t.copy_id,
            copy_code=code,
            title_name=name,
            shelf=shelves.get(c.home_shelf_zone_id) if c.home_shelf_zone_id else None,
            copy_status=c.status,
            reason=t.reason,  # type: ignore[arg-type]
            status=t.status,  # type: ignore[arg-type]
            uses_at_create=t.uses_at_create,
            created_at=t.created_at,
            closed_at=t.closed_at,
            result=t.result,  # type: ignore[arg-type]
            missing=list(t.missing or []),
            note=t.note,
            manifest=[ManifestItem.model_validate(i) for i in manifests.get(t.copy_id, [])],
        )
        for t, code, name, c in rows
    ]


async def list_tasks(
    session: AsyncSession, status: str | None = INSPECT_OPEN, copy_id: uuid.UUID | None = None
) -> list[InspectionOut]:
    stmt = select(InspectionTask.id).where(InspectionTask.store_id == current_store_id())
    if status:
        stmt = stmt.where(InspectionTask.status == status)
    if copy_id:
        stmt = stmt.where(InspectionTask.copy_id == copy_id)
    order = (
        InspectionTask.created_at.asc()
        if status == INSPECT_OPEN
        else InspectionTask.created_at.desc()
    )
    ids = list(await session.scalars(stmt.order_by(order).limit(LIST_MAX)))
    outs = {o.id: o for o in await _outs(session, ids)}
    return [outs[i] for i in ids]
