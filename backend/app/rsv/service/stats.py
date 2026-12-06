"""RSV 给 DAT 的只读统计接口（S13a，DAT-08）：只有状态和时刻，不含顾客资料。"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.rsv.models import Party, Reservation


@dataclass(frozen=True)
class ReservationStat:
    status: str  # PENDING / CONFIRMED / CANCELLED / ARRIVED / NO_SHOW
    start_at: datetime


@dataclass(frozen=True)
class PartyStat:
    status: str  # OPEN / CONFIRMED / CANCELLED / COMPLETED
    start_at: datetime
    arrived: bool  # 关联过入桌


async def stat_reservations(
    session: AsyncSession, t0: datetime, t1: datetime
) -> list[ReservationStat]:
    """开始时刻在 [t0, t1) 的预约。"""
    rows = await session.execute(
        select(Reservation.status, Reservation.start_at).where(
            Reservation.store_id == current_store_id(),
            Reservation.start_at >= t0,
            Reservation.start_at < t1,
        )
    )
    return [ReservationStat(*r) for r in rows.all()]


async def stat_parties(session: AsyncSession, t0: datetime, t1: datetime) -> list[PartyStat]:
    """开始时刻在 [t0, t1) 的拼团。"""
    rows = await session.execute(
        select(Party.status, Party.start_at, Party.arrived_table_session_id).where(
            Party.store_id == current_store_id(),
            Party.start_at >= t0,
            Party.start_at < t1,
        )
    )
    return [PartyStat(status=s, start_at=a, arrived=ts is not None) for s, a, ts in rows.all()]
