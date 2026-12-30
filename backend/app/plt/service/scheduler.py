"""进程内调度器（ADR 0007）。

- 用 @job("名称", every=timedelta(...)) 登记定时任务，任务函数接收一个数据库会话。
- 每次执行前取 PostgreSQL 事务级 advisory lock，并检查上次开始时间：
  多个实例同时触发同一个任务时，只有一个会执行。
- 任务出错时记录到 job_state.last_error，下一个周期再执行。
"""

import asyncio
import logging
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import UnitOfWork
from app.core.logging import mask_text
from app.plt.models import JobState

logger = logging.getLogger("app.plt.scheduler")

JobFn = Callable[[AsyncSession], Awaitable[None]]


@dataclass(frozen=True)
class Job:
    name: str
    every: timedelta
    fn: JobFn


_jobs: dict[str, Job] = {}


def job(name: str, *, every: timedelta) -> Callable[[JobFn], JobFn]:
    def decorator(fn: JobFn) -> JobFn:
        if name in _jobs:
            raise ValueError(f"定时任务 {name} 已经登记过")
        _jobs[name] = Job(name, every, fn)
        return fn

    return decorator


def unregister(name: str) -> None:
    _jobs.pop(name, None)


def registered_jobs() -> list[Job]:
    return list(_jobs.values())


async def run_job_once(j: Job) -> bool:
    """尝试执行一次任务。返回 True 表示本实例执行了它。"""
    async with UnitOfWork() as s:
        locked = (
            await s.execute(
                select(func.pg_try_advisory_xact_lock(func.hashtext(f"plt.job:{j.name}")))
            )
        ).scalar_one()
        if not locked:
            return False
        state = await s.get(JobState, j.name, with_for_update=True)
        now = clock.now()
        if state is not None and state.last_started_at + j.every > now:
            return False
        await s.execute(
            insert(JobState)
            .values(name=j.name, last_started_at=now)
            .on_conflict_do_update(index_elements=["name"], set_={"last_started_at": now})
        )
        error: str | None = None
        try:
            async with s.begin_nested():
                await j.fn(s)
        except Exception:  # noqa: BLE001 — 记录错误，下个周期重试
            logger.exception("定时任务出错", extra={"job": j.name})
            error = mask_text(traceback.format_exc(limit=5))[-4000:]  # 会存进数据库（S49）
        state = await s.get(JobState, j.name)
        assert state is not None
        state.last_finished_at = clock.now()
        state.last_error = error
        return True


async def run_forever(stop: asyncio.Event, tick_seconds: float = 1.0) -> None:
    while not stop.is_set():
        for j in registered_jobs():
            try:
                await run_job_once(j)
            except Exception:  # noqa: BLE001 — 调度循环不能因为单次错误退出
                logger.exception("调度器出错", extra={"job": j.name})
        try:
            await asyncio.wait_for(stop.wait(), timeout=tick_seconds)
        except TimeoutError:
            pass
