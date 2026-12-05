"""S1-AC-04：多个实例同时触发同一个定时任务，只执行一次。"""

import asyncio
from datetime import UTC, datetime, timedelta

from app.core import clock
from app.core.db import UnitOfWork
from app.plt.models import JobState
from app.plt.service.scheduler import Job, run_job_once

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


async def test_concurrent_triggers_run_once_and_respect_interval():
    clock.set_clock(clock.FrozenClock(T0))
    calls = 0

    async def work(session) -> None:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.2)

    j = Job("test.job", timedelta(minutes=5), work)
    results = await asyncio.gather(run_job_once(j), run_job_once(j), run_job_once(j))
    assert sorted(results) == [False, False, True]
    assert calls == 1
    # 周期未到，不再执行
    assert await run_job_once(j) is False
    clock._clock.advance(timedelta(minutes=5))  # type: ignore[attr-defined]
    assert await run_job_once(j) is True
    assert calls == 2


async def test_job_error_recorded():
    clock.set_clock(clock.FrozenClock(T0))

    async def boom(session) -> None:
        raise RuntimeError("boom")

    assert await run_job_once(Job("test.boom", timedelta(minutes=1), boom)) is True
    async with UnitOfWork() as s:
        state = await s.get(JobState, "test.boom")
    assert state is not None and "boom" in (state.last_error or "")
    assert state.last_finished_at == T0
