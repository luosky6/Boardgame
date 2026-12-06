"""门店二维地图（STR-05）：读取、整张图替换保存。"""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit
from app.str.models import LayoutElement, ShelfZone, Store, StoreTable
from app.str.schemas import LAYOUT_COLS, LAYOUT_ROWS, LayoutIn, LayoutOut
from app.str.service.store import _load


async def get_layout(session: AsyncSession, store_id: uuid.UUID | None = None) -> LayoutOut:
    store = await _load(session, store_id)
    rows = (
        await session.execute(
            select(LayoutElement)
            .where(LayoutElement.store_id == store.id)
            .order_by(LayoutElement.y, LayoutElement.x, LayoutElement.id)
        )
    ).scalars()
    return LayoutOut.model_validate(
        {"version": store.layout_version, "elements": list(rows)}, from_attributes=True
    )


async def _check(session: AsyncSession, store: Store, data: LayoutIn) -> None:
    seen: set[uuid.UUID] = set()
    tables = set(
        (await session.execute(select(StoreTable.id).where(StoreTable.store_id == store.id)))
        .scalars()
        .all()
    )
    shelves = set(
        (await session.execute(select(ShelfZone.id).where(ShelfZone.store_id == store.id)))
        .scalars()
        .all()
    )
    for i, e in enumerate(data.elements):
        if e.x + e.w > LAYOUT_COLS or e.y + e.h > LAYOUT_ROWS:
            raise AppError("STR_LAYOUT_OUT_OF_BOUNDS", f"第 {i + 1} 个元素超出画布")
        if e.kind in ("TABLE", "SHELF"):
            if e.ref_id is None:
                raise AppError("STR_LAYOUT_REF_REQUIRED", f"第 {i + 1} 个元素没有关联桌位或货架")
            pool = tables if e.kind == "TABLE" else shelves
            if e.ref_id not in pool:
                raise AppError("STR_LAYOUT_REF_NOT_FOUND", f"第 {i + 1} 个元素关联的对象不存在")
            if e.ref_id in seen:
                raise AppError("STR_LAYOUT_REF_DUPLICATE", "同一张桌或同一个货架只能摆一次")
            seen.add(e.ref_id)
        elif e.ref_id is not None:
            raise AppError("STR_LAYOUT_REF_UNEXPECTED", f"第 {i + 1} 个元素不能关联对象")


async def save_layout(
    session: AsyncSession, data: LayoutIn, *, actor: Principal, store_id: uuid.UUID | None = None
) -> LayoutOut:
    store = await _load(session, store_id or current_store_id(), lock=True)
    if store.layout_version != data.version:
        raise Conflict("STR_VERSION_CONFLICT", "地图已被他人修改，请刷新后重试")
    await _check(session, store, data)
    before = (
        await session.execute(select(LayoutElement.id).where(LayoutElement.store_id == store.id))
    ).all()
    await session.execute(delete(LayoutElement).where(LayoutElement.store_id == store.id))
    for e in data.elements:
        session.add(
            LayoutElement(
                id=new_id(),
                store_id=store.id,
                kind=e.kind,
                ref_id=e.ref_id,
                label=e.label or None,
                x=e.x,
                y=e.y,
                w=e.w,
                h=e.h,
            )
        )
    store.layout_version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="str.layout.save",
        target_type="store",
        target_id=store.id,
        before={"elements": len(before)},
        after={"elements": len(data.elements), "version": store.layout_version},
        store_id=store.id,
    )
    return await get_layout(session, store.id)
