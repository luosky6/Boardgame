"""OPS 给 DAT 的只读统计接口（S9a spec §6）。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.ops.models import (
    DONE,
    EXC_OPEN,
    IN_PROGRESS,
    OPEN,
    ExceptionCase,
    ServiceTicket,
    UnmetDemand,
)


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


# ---------- 运营报表（S13a，DAT-08） ----------


@dataclass(frozen=True)
class TicketStat:
    type: str
    status: str
    created_at: datetime
    claimed_at: datetime | None
    done_at: datetime | None


async def stat_tickets(session: AsyncSession, t0: datetime, t1: datetime) -> list[TicketStat]:
    """创建时刻在 [t0, t1) 的工单（不含备注、顾客等资料）。"""
    rows = await session.execute(
        select(
            ServiceTicket.type,
            ServiceTicket.status,
            ServiceTicket.created_at,
            ServiceTicket.claimed_at,
            ServiceTicket.done_at,
        ).where(
            ServiceTicket.store_id == current_store_id(),
            ServiceTicket.created_at >= t0,
            ServiceTicket.created_at < t1,
        )
    )
    return [TicketStat(*r) for r in rows.all()]


@dataclass(frozen=True)
class ExceptionStat:
    type: str
    status: str  # OPEN / RESOLVED / DISMISSED（当前）
    opened_at: datetime


async def stat_exceptions(session: AsyncSession, t0: datetime, t1: datetime) -> list[ExceptionStat]:
    """打开时刻在 [t0, t1) 的异常。"""
    rows = await session.execute(
        select(ExceptionCase.type, ExceptionCase.status, ExceptionCase.opened_at).where(
            ExceptionCase.store_id == current_store_id(),
            ExceptionCase.opened_at >= t0,
            ExceptionCase.opened_at < t1,
        )
    )
    return [ExceptionStat(*r) for r in rows.all()]


async def unmet_counts(session: AsyncSession, first: date, last: date) -> dict[str, int]:
    """营业日在区间内的未满足需求登记，按类型计数。"""
    rows = await session.execute(
        select(UnmetDemand.kind, func.count())
        .where(
            UnmetDemand.store_id == current_store_id(),
            UnmetDemand.business_day >= first,
            UnmetDemand.business_day <= last,
        )
        .group_by(UnmetDemand.kind)
    )
    return {k: n for k, n in rows.all()}


async def unmet_by_title(session: AsyncSession, first: date, last: date) -> dict[uuid.UUID, int]:
    """营业日在区间内、指明了作品的"想玩但没空闲"登记，按作品计数（S17 采购建议）。"""
    rows = await session.execute(
        select(UnmetDemand.title_id, func.count())
        .where(
            UnmetDemand.store_id == current_store_id(),
            UnmetDemand.kind == "GAME_UNAVAILABLE",
            UnmetDemand.title_id.is_not(None),
            UnmetDemand.business_day >= first,
            UnmetDemand.business_day <= last,
        )
        .group_by(UnmetDemand.title_id)
    )
    return {t: int(n) for t, n in rows.all() if t}
