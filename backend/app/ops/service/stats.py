"""OPS 给 DAT 的只读统计接口（S9a spec §6）。"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.ops.models import DONE, EXC_OPEN, IN_PROGRESS, OPEN, ExceptionCase, ServiceTicket


@dataclass(frozen=True)
class LiveCounts:
    tickets_open: int
    tickets_in_progress: int
    exceptions_open: int


async def live_counts(session: AsyncSession) -> LiveCounts:
    store = current_store_id()
    rows = dict(
        (
            await session.execute(
                select(ServiceTicket.status, func.count())
                .where(
                    ServiceTicket.store_id == store,
                    ServiceTicket.status.in_((OPEN, IN_PROGRESS)),
                )
                .group_by(ServiceTicket.status)
            )
        ).all()
    )
    exc = await session.scalar(
        select(func.count())
        .select_from(ExceptionCase)
        .where(ExceptionCase.store_id == store, ExceptionCase.status == EXC_OPEN)
    )
    return LiveCounts(rows.get(OPEN, 0), rows.get(IN_PROGRESS, 0), int(exc or 0))


async def reshelve_minutes(session: AsyncSession, t0: datetime, t1: datetime) -> list[float]:
    """完成时间在 [t0, t1) 的归位工单：完成 − 创建（分钟）。"""
    rows = await session.execute(
        select(ServiceTicket.created_at, ServiceTicket.done_at).where(
            ServiceTicket.store_id == current_store_id(),
            ServiceTicket.type == "RESHELVE",
            ServiceTicket.status == DONE,
            ServiceTicket.done_at >= t0,
            ServiceTicket.done_at < t1,
        )
    )
    return [(d - c).total_seconds() / 60 for c, d in rows.all() if d]
