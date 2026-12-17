"""员工工作记录（OPS-07，S8b spec §6）：只读汇总，不建表，没有手工工时。

来源：工单（完成数、处理时长、教学）、清单勾选、交接班。区间按营业日，最长 31 天。
"""

import uuid
from collections import Counter
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.store import current_store_id
from app.gam import service as gam
from app.iam import service as iam
from app.ops.models import DONE, ServiceTicket
from app.ops.schemas import CountRow, WorkReport, WorkRow
from app.ops.service import checklists, handovers, settings
from app.ops.service.tickets import TEACH_TYPES
from app.str import service as str_service


async def report(
    session: AsyncSession, start: date, end: date, *, staff_id: uuid.UUID | None = None
) -> WorkReport:
    limit = (await settings.get_settings(session)).work_report_max_days
    if end < start or (end - start).days + 1 > limit:
        raise AppError("OPS_RANGE", f"日期区间不对（最长 {limit} 天）", details={"limit": limit})
    t0, t1 = await str_service.day_bounds(session, start, end)
    stmt = select(ServiceTicket).where(
        ServiceTicket.store_id == current_store_id(),
        ServiceTicket.status == DONE,
        ServiceTicket.done_at >= t0,
        ServiceTicket.done_at < t1,
        ServiceTicket.assignee_staff_id.is_not(None),
    )
    if staff_id:
        stmt = stmt.where(ServiceTicket.assignee_staff_id == staff_id)
    done = list(await session.scalars(stmt))
    items = await checklists.items_done_by(session, start, end)
    given, taken = await handovers.counts_by_staff(session, t0, t1)

    ids: set[uuid.UUID] = {t.assignee_staff_id for t in done if t.assignee_staff_id}
    ids |= set(items) | set(given) | set(taken)
    if staff_id:
        ids = {staff_id}
    names = await iam.staff_names(session, list(ids))
    titles = await gam.title_names(
        session, list({t.teach_title_id for t in done if t.teach_title_id})
    )

    rows: list[WorkRow] = []
    for sid in ids:
        mine = [t for t in done if t.assignee_staff_id == sid]
        handled = [
            (t.done_at - t.claimed_at).total_seconds() / 60
            for t in mine
            if t.claimed_at and t.done_at
        ]
        teach = [t for t in mine if t.type in TEACH_TYPES]
        teach_minutes = sum(
            (t.done_at - t.claimed_at).total_seconds() / 60
            for t in teach
            if t.claimed_at and t.done_at
        )
        top = Counter(t.teach_title_id for t in teach if t.teach_title_id).most_common(5)
        rows.append(
            WorkRow(
                staff_id=sid,
                staff_name=names.get(sid, "店员"),
                tickets_done=len(mine),
                done_by_type=dict(Counter(t.type for t in mine)),
                avg_handle_minutes=round(sum(handled) / len(handled)) if handled else None,
                teach_count=len(teach),
                teach_players=sum(t.teach_players or 0 for t in teach),
                teach_minutes=round(teach_minutes),
                teach_titles=[
                    CountRow(key=str(k), label=titles.get(k, "（已删除）"), count=n) for k, n in top
                ],
                checklist_items=items.get(sid, 0),
                handovers_given=given.get(sid, 0),
                handovers_taken=taken.get(sid, 0),
            )
        )
    rows.sort(key=lambda r: (-r.tickets_done, -r.checklist_items, r.staff_name))
    return WorkReport(start=start, end=end, rows=rows)
