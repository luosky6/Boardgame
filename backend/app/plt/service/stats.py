"""PLT 给 DAT 的只读接口（S9c spec §7a）：事件投递和定时任务的健康状况、业务事件导出。"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.plt.models import JobState, Outbox

FAILED = "FAILED"


@dataclass(frozen=True)
class FailedEvent:
    id: uuid.UUID
    event_type: str
    occurred_at: datetime
    attempts: int


@dataclass(frozen=True)
class FailingJob:
    name: str
    last_started_at: datetime


@dataclass(frozen=True)
class EventRow:
    id: uuid.UUID
    event_type: str
    occurred_at: datetime
    entity_key: str | None
    status: str
    payload: dict[str, Any]


async def failed_events(session: AsyncSession, limit: int = 500) -> list[FailedEvent]:
    """投递多次失败、已放弃的事件（本门店的和不属于门店的）。"""
    rows = await session.execute(
        select(Outbox.id, Outbox.event_type, Outbox.occurred_at, Outbox.attempts)
        .where(
            Outbox.status == FAILED,
            (Outbox.store_id == current_store_id()) | Outbox.store_id.is_(None),
        )
        .order_by(Outbox.occurred_at.desc())
        .limit(limit)
    )
    return [FailedEvent(*r) for r in rows.all()]


async def failing_jobs(session: AsyncSession) -> list[FailingJob]:
    """最近一次执行报错的定时任务（只给任务名，错误原文不外传）。"""
    rows = await session.execute(
        select(JobState.name, JobState.last_started_at).where(JobState.last_error.is_not(None))
    )
    return [FailingJob(*r) for r in rows.all()]


async def event_export_rows(session: AsyncSession, t0: datetime, t1: datetime) -> list[EventRow]:
    """发生时间在 [t0, t1) 的业务事件（导出用；内容只含业务 ID，events.md §1）。"""
    rows = await session.execute(
        select(
            Outbox.id,
            Outbox.event_type,
            Outbox.occurred_at,
            Outbox.entity_key,
            Outbox.status,
            Outbox.payload,
        )
        .where(
            (Outbox.store_id == current_store_id()) | Outbox.store_id.is_(None),
            Outbox.occurred_at >= t0,
            Outbox.occurred_at < t1,
        )
        .order_by(Outbox.occurred_at)
    )
    return [EventRow(*r) for r in rows.all()]
