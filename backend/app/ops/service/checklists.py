"""检查清单（OPS-05，S8b spec §3）：店长维护模板，店员按营业日逐项勾选。

- 执行 (模板, 营业日) 唯一，第一次勾选时创建并快照条目文字；当天改模板不影响已开始的执行。
- 条目执行 (执行, key) 唯一；同一状态重复提交幂等。
"""

import secrets
import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.ops.models import ChecklistRun, ChecklistRunItem, ChecklistTemplate
from app.ops.schemas import (
    CheckIn,
    ChecklistItem,
    ChecklistItemState,
    ChecklistTemplateIn,
    ChecklistTemplateOut,
    ChecklistToday,
)
from app.plt.service import audit
from app.str import service as str_service

KIND_ORDER = {"OPEN": 0, "DAILY": 1, "CLOSE": 2}


# ---------- 模板 ----------


def _template_out(t: ChecklistTemplate) -> ChecklistTemplateOut:
    return ChecklistTemplateOut(
        id=t.id,
        name=t.name,
        kind=t.kind,  # type: ignore[arg-type]
        items=[ChecklistItem(**i) for i in t.items],
        active=t.active,
        sort=t.sort,
        updated_at=t.updated_at,
    )


async def list_templates(session: AsyncSession) -> list[ChecklistTemplateOut]:
    rows = await session.scalars(
        select(ChecklistTemplate).where(ChecklistTemplate.store_id == current_store_id())
    )
    ordered = sorted(rows, key=lambda t: (KIND_ORDER[t.kind], t.sort, t.name))
    return [_template_out(t) for t in ordered]


def _items(
    data: ChecklistTemplateIn, old: list[dict[str, str]] | None = None
) -> list[dict[str, str]]:
    known = {i["key"] for i in old or []}
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for i in data.items:
        key = i.key if i.key and i.key in known and i.key not in seen else secrets.token_hex(6)
        seen.add(key)
        out.append({"key": key, "text": i.text})
    return out


async def create_template(
    session: AsyncSession, data: ChecklistTemplateIn, *, actor: Principal
) -> ChecklistTemplateOut:
    t = ChecklistTemplate(
        id=new_id(),
        store_id=current_store_id(),
        name=data.name,
        kind=data.kind,
        items=_items(data),
        active=data.active,
        sort=data.sort,
        updated_at=clock.now(),
    )
    session.add(t)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="ops.checklist.template",
        target_type="checklist_template",
        target_id=t.id,
        after={"name": t.name, "kind": t.kind, "items": len(t.items)},
    )
    return _template_out(t)


async def update_template(
    session: AsyncSession, tid: uuid.UUID, data: ChecklistTemplateIn, *, actor: Principal
) -> ChecklistTemplateOut:
    t = await session.get(ChecklistTemplate, tid, with_for_update=True)
    if t is None or t.store_id != current_store_id():
        raise NotFound("OPS_TEMPLATE_NOT_FOUND", "清单模板不存在")
    before = {"name": t.name, "active": t.active, "items": len(t.items)}
    t.name = data.name
    t.kind = data.kind
    t.items = _items(data, t.items)
    t.active = data.active
    t.sort = data.sort
    t.updated_at = clock.now()
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="ops.checklist.template",
        target_type="checklist_template",
        target_id=t.id,
        before=before,
        after={"name": t.name, "active": t.active, "items": len(t.items)},
    )
    return _template_out(t)


# ---------- 今天 ----------


async def _runs(session: AsyncSession, day: date) -> dict[uuid.UUID, ChecklistRun]:
    rows = await session.scalars(
        select(ChecklistRun).where(
            ChecklistRun.store_id == current_store_id(), ChecklistRun.business_day == day
        )
    )
    return {r.template_id: r for r in rows}


async def today(session: AsyncSession, day: date | None = None) -> list[ChecklistToday]:
    """启用的模板 + 今天已开始执行的（即使模板后来停用）。"""
    day = day or await str_service.business_day(session)
    templates = await session.scalars(
        select(ChecklistTemplate).where(ChecklistTemplate.store_id == current_store_id())
    )
    runs = await _runs(session, day)
    picked = [t for t in templates if t.active or t.id in runs]
    items: dict[uuid.UUID, dict[str, ChecklistRunItem]] = {}
    if runs:
        rows = await session.scalars(
            select(ChecklistRunItem).where(
                ChecklistRunItem.run_id.in_([r.id for r in runs.values()])
            )
        )
        for it in rows:
            items.setdefault(it.run_id, {})[it.item_key] = it
    names = await iam.staff_names(
        session, list({it.staff_id for d in items.values() for it in d.values()})
    )
    out: list[ChecklistToday] = []
    for t in sorted(picked, key=lambda t: (KIND_ORDER[t.kind], t.sort, t.name)):
        run = runs.get(t.id)
        state = items.get(run.id, {}) if run else {}
        src = run.items if run else t.items
        rows_out = []
        for i in src:
            it = state.get(i["key"])
            rows_out.append(
                ChecklistItemState(
                    key=i["key"],
                    text=i["text"],
                    done=bool(it and it.done),
                    note=it.note if it else None,
                    staff_name=names.get(it.staff_id) if it else None,
                    updated_at=it.updated_at if it else None,
                )
            )
        out.append(
            ChecklistToday(
                template_id=t.id,
                name=run.name if run else t.name,
                kind=(run.kind if run else t.kind),  # type: ignore[arg-type]
                business_day=day,
                started=run is not None,
                done_count=sum(1 for r in rows_out if r.done),
                items=rows_out,
            )
        )
    return out


async def _ensure_run(session: AsyncSession, t: ChecklistTemplate, day: date) -> ChecklistRun:
    stmt = select(ChecklistRun).where(
        ChecklistRun.template_id == t.id, ChecklistRun.business_day == day
    )
    run = (await session.execute(stmt)).scalar_one_or_none()
    if run:
        return run
    run = ChecklistRun(
        id=new_id(),
        store_id=t.store_id,
        template_id=t.id,
        business_day=day,
        name=t.name,
        kind=t.kind,
        items=list(t.items),
        created_at=clock.now(),
    )
    try:
        async with session.begin_nested():
            session.add(run)
            await session.flush()
    except IntegrityError:  # 并发：别人刚建了
        run = (await session.execute(stmt)).scalar_one()
    return run


async def check(
    session: AsyncSession,
    template_id: uuid.UUID,
    key: str,
    data: CheckIn,
    *,
    actor: Principal,
) -> ChecklistToday:
    t = await session.get(ChecklistTemplate, template_id)
    if t is None or t.store_id != current_store_id():
        raise NotFound("OPS_TEMPLATE_NOT_FOUND", "清单模板不存在")
    day = await str_service.business_day(session)
    runs = await _runs(session, day)
    if not t.active and template_id not in runs:
        raise Conflict("OPS_TEMPLATE_INACTIVE", "这张清单已停用")
    run = runs.get(template_id) or await _ensure_run(session, t, day)
    if key not in {i["key"] for i in run.items}:
        raise NotFound("OPS_ITEM_NOT_FOUND", "清单条目不存在")
    stmt = (
        select(ChecklistRunItem)
        .where(ChecklistRunItem.run_id == run.id, ChecklistRunItem.item_key == key)
        .with_for_update()
    )
    it = (await session.execute(stmt)).scalar_one_or_none()
    if it is None:
        it = ChecklistRunItem(
            id=new_id(),
            run_id=run.id,
            item_key=key,
            done=data.done,
            note=data.note or None,
            staff_id=actor.staff_id,
            updated_at=clock.now(),
        )
        try:
            async with session.begin_nested():
                session.add(it)
                await session.flush()
        except IntegrityError:
            it = (await session.execute(stmt)).scalar_one()
            _apply(it, data, actor)
    else:
        _apply(it, data, actor)
    await session.flush()
    return next(c for c in await today(session, day) if c.template_id == template_id)


def _apply(it: ChecklistRunItem, data: CheckIn, actor: Principal) -> None:
    note = data.note or None
    if it.done == data.done and it.note == note:
        return  # 幂等
    it.done = data.done
    it.note = note
    it.staff_id = actor.staff_id  # type: ignore[assignment]
    it.updated_at = clock.now()


async def gaps(session: AsyncSession) -> list[tuple[str, str]]:
    """今天启用模板里还没勾的条目（模板名，条目文字），交班汇总用。"""
    return [(c.name, i.text) for c in await today(session) for i in c.items if not i.done]


async def items_done_by(session: AsyncSession, start: date, end: date) -> dict[uuid.UUID, int]:
    """区间内每位员工勾选（done）的条目数，工作记录用。"""
    rows = await session.execute(
        select(ChecklistRunItem.staff_id, func.count())
        .join(ChecklistRun, ChecklistRun.id == ChecklistRunItem.run_id)
        .where(
            ChecklistRun.store_id == current_store_id(),
            ChecklistRun.business_day.between(start, end),
            ChecklistRunItem.done.is_(True),
        )
        .group_by(ChecklistRunItem.staff_id)
    )
    return {sid: n for sid, n in rows.all()}
