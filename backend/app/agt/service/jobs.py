"""工作台的后台任务（S27d plan §5）。

进程内执行：新建时运行中的不到上限就立刻起协程，否则排队；定时任务 agt.jobs 每分钟补起排队的、
把心跳停了的（进程重启过）重新排队，满 3 次标失败。
结果只在最后一步一次写入，重试不会留下一半的数据。
示例任务 MONTH_SUMMARY：依次取店铺状况、运营、渠道、采购建议，不调用模型（免费）。
"""

import asyncio
import calendar
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import (
    JOB_CANCELLED,
    JOB_DONE,
    JOB_FAILED,
    JOB_RUNNING,
    MANAGER,
    QUEUED,
    AgtJob,
)
from app.agt.schemas import WbJobOut
from app.agt.service import tools
from app.agt.service.settings import get_settings
from app.agt.service.subject import Subject
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.rul import service as rul

log = logging.getLogger(__name__)

STALE = timedelta(minutes=2)  # 心跳停了这么久：进程重启过
MAX_ATTEMPTS = 3

Progress = Callable[[int, str], Awaitable[None]]
Handler = Callable[[dict[str, Any], Progress], Awaitable[dict[str, Any]]]

_running: dict[uuid.UUID, asyncio.Task[None]] = {}


# ---------- 示例任务：月度经营小结 ----------


def month_range(month: str) -> tuple[date, date]:
    y, m = (int(x) for x in month.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


_JOB_WHO = Subject(MANAGER, "job", None, None)


async def _month_summary(params: dict[str, Any], progress: Progress) -> dict[str, Any]:
    first, last = month_range(str(params["month"]))
    ctx = tools.Ctx(who=_JOB_WHO, network="", visitor="", turn_id=uuid.UUID(int=0))
    rng = tools.RangeArgs(start=first, end=last)
    parts: dict[str, Any] = {}
    steps: list[tuple[str, str, Callable[[], Awaitable[tools.Result]]]] = [
        ("overview", "取店铺状况", lambda: tools._an_overview(ctx, rng)),
        ("ops", "取运营情况", lambda: tools._an_ops(ctx, rng)),
        ("channels", "取获客渠道", lambda: tools._an_channels(ctx, rng)),
        ("purchase", "取采购建议", lambda: tools._an_purchase(ctx, tools.NoArgs())),
    ]
    for i, (key, text, fn) in enumerate(steps):
        await progress(i * 25, text)
        res = await fn()
        if res.error:
            raise JobFailed(res.error)
        parts[key] = tools.scrub(res.for_model)
    await progress(100, "完成")
    return {"month": params["month"], "range": f"{first} ~ {last}", **parts}


# ---------- 规则书建库、重新测试（S24c）----------


async def _rule_build(params: dict[str, Any], progress: Progress) -> dict[str, Any]:
    staff = uuid.UUID(params["staff_id"])
    who = Principal(
        actor_type="USER", actor_id=str(staff), staff_id=staff, role_code=params["role"]
    )
    try:
        return await rul.run_build(uuid.UUID(params["build_id"]), who, progress)
    except rul.BuildStop as e:
        raise JobFailed(e.code) from e


HANDLERS: dict[str, Handler] = {
    "MONTH_SUMMARY": _month_summary,
    "RULE_KB": _rule_build,
    "RULE_TEST": _rule_build,
    "RULE_LESSON": _rule_build,
    "RULE_QUIZ": _rule_build,
}
KIND_TEXT = {
    "MONTH_SUMMARY": "月度经营小结",
    "RULE_KB": "规则书建库",
    "RULE_TEST": "规则库重新测试",
    "RULE_LESSON": "起草讲解",
    "RULE_QUIZ": "讲解学完测试",
}


class JobFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------- 新建、查看、重试、取消 ----------


def out(j: AgtJob) -> WbJobOut:
    about = j.params.get("month") or j.params.get("title", "")
    return WbJobOut(
        id=j.id,
        session_id=j.session_id,
        kind=j.kind,
        title=f"{KIND_TEXT.get(j.kind, j.kind)} {about}".strip(),
        status=j.status,
        progress=j.progress,
        step_text=j.step_text,
        result=j.result,
        error=j.error,
        attempts=j.attempts,
        created_at=j.created_at,
        finished_at=j.finished_at,
        seen=j.seen_at is not None,
    )


async def create(
    session: AsyncSession,
    *,
    owner: uuid.UUID,
    kind: str,
    params: dict[str, Any],
    session_id: uuid.UUID | None,
) -> AgtJob:
    job = AgtJob(
        id=new_id(),
        store_id=current_store_id(),
        session_id=session_id,
        owner_staff_id=owner,
        kind=kind,
        status=QUEUED,
        params=params,
        created_at=clock.now(),
    )
    session.add(job)
    await session.flush()
    return job


async def _mine(session: AsyncSession, jid: uuid.UUID, principal: Principal) -> AgtJob:
    job = await session.get(AgtJob, jid, with_for_update=True)
    if (
        job is None
        or job.store_id != current_store_id()
        or job.owner_staff_id != principal.staff_id
    ):
        raise NotFound("AGT_JOB_NOT_FOUND", "任务不存在")
    return job


async def build_of(session: AsyncSession, jid: uuid.UUID, principal: Principal) -> uuid.UUID:
    """本人的规则书建库任务 → 建库编号。"""
    job = await _mine(session, jid, principal)
    if job.kind != "RULE_KB":
        raise NotFound("AGT_JOB_NOT_FOUND", "任务不存在")
    return uuid.UUID(job.params["build_id"])


async def list_jobs(session: AsyncSession, principal: Principal) -> list[WbJobOut]:
    rows = await session.scalars(
        select(AgtJob)
        .where(AgtJob.store_id == current_store_id(), AgtJob.owner_staff_id == principal.staff_id)
        .order_by(AgtJob.created_at.desc())
        .limit(50)
    )
    return [out(j) for j in rows]


async def retry(session: AsyncSession, jid: uuid.UUID, principal: Principal) -> WbJobOut:
    job = await _mine(session, jid, principal)
    if job.status not in (JOB_FAILED, JOB_CANCELLED):
        raise Conflict("AGT_JOB_STATE", "只有失败或取消的任务能重试")
    job.status, job.progress, job.step_text, job.error = QUEUED, 0, None, None
    job.attempts, job.finished_at, job.seen_at = 0, None, None
    return out(job)


async def cancel(session: AsyncSession, jid: uuid.UUID, principal: Principal) -> WbJobOut:
    job = await _mine(session, jid, principal)
    if job.status in (QUEUED, JOB_RUNNING):
        job.status, job.finished_at = JOB_CANCELLED, clock.now()
        if (task := _running.get(job.id)) is not None:
            task.cancel()
    return out(job)


async def seen(session: AsyncSession, jid: uuid.UUID, principal: Principal) -> WbJobOut:
    job = await _mine(session, jid, principal)
    if job.seen_at is None and job.status in (JOB_DONE, JOB_FAILED):
        job.seen_at = clock.now()
    return out(job)


# ---------- 执行 ----------


async def kick() -> None:
    """运行中的不到上限就从队列里取出来开跑（本进程）。"""
    async with UnitOfWork() as session:
        s = await get_settings(session)
        free = s.wb_jobs_parallel - len(_running)
        if free <= 0:
            return
        rows = list(
            await session.scalars(
                select(AgtJob)
                .where(AgtJob.store_id == current_store_id(), AgtJob.status == QUEUED)
                .order_by(AgtJob.created_at)
                .limit(free)
                .with_for_update(skip_locked=True)
            )
        )
        now = clock.now()
        for job in rows:
            job.status, job.started_at, job.heartbeat_at = JOB_RUNNING, now, now
            job.attempts += 1
        minutes = s.wb_job_minutes
    for job in rows:
        _running[job.id] = asyncio.create_task(_run(job.id, job.kind, dict(job.params), minutes))


async def _set(jid: uuid.UUID, **values: Any) -> bool:
    """只改仍在运行的任务（被取消的不再写）。"""
    async with UnitOfWork() as session:
        res = await session.execute(
            update(AgtJob).where(AgtJob.id == jid, AgtJob.status == JOB_RUNNING).values(**values)
        )
        return bool(res.rowcount)  # type: ignore[attr-defined]


async def _run(jid: uuid.UUID, kind: str, params: dict[str, Any], minutes: int) -> None:
    async def progress(pct: int, text: str) -> None:
        await _set(jid, progress=pct, step_text=text, heartbeat_at=clock.now())

    try:
        handler = HANDLERS.get(kind)
        if handler is None:
            raise JobFailed("UNKNOWN_KIND")
        async with asyncio.timeout(minutes * 60):
            result = await handler(params, progress)
        # 只在最后一步一次写入结果
        await _set(
            jid, status=JOB_DONE, progress=100, result=result, finished_at=clock.now(), error=None
        )
    except asyncio.CancelledError:
        pass  # 取消接口已经改了状态
    except TimeoutError:
        await _set(jid, status=JOB_FAILED, error="TIMEOUT", finished_at=clock.now())
    except JobFailed as e:
        await _set(jid, status=JOB_FAILED, error=e.code[:64], finished_at=clock.now())
    except Exception:
        log.exception("agt_job_failed kind=%s", kind)
        with contextlib.suppress(Exception):
            await _set(jid, status=JOB_FAILED, error="ERROR", finished_at=clock.now())
    finally:
        _running.pop(jid, None)
        with contextlib.suppress(Exception):
            await kick()


async def sweep(session: AsyncSession) -> int:
    """心跳停了的运行中任务（进程重启过）：重新排队，满 3 次标失败；超时的标失败。"""
    s = await get_settings(session)
    now = clock.now()
    rows = list(
        await session.scalars(
            select(AgtJob)
            .where(
                AgtJob.store_id == current_store_id(),
                AgtJob.status == JOB_RUNNING,
                AgtJob.id.not_in(list(_running) or [uuid.UUID(int=0)]),
                func.coalesce(AgtJob.heartbeat_at, AgtJob.started_at) < now - STALE,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for job in rows:
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.error, job.finished_at = JOB_FAILED, "RESTARTED", now
        else:
            job.status, job.progress, job.step_text = QUEUED, 0, None
    late = await session.scalars(
        select(AgtJob).where(
            AgtJob.store_id == current_store_id(),
            AgtJob.status == JOB_RUNNING,
            AgtJob.started_at < now - timedelta(minutes=s.wb_job_minutes + 1),
        )
    )
    for job in late:
        job.status, job.error, job.finished_at = JOB_FAILED, "TIMEOUT", now
        if (task := _running.get(job.id)) is not None:
            task.cancel()
    return len(rows)


async def join_all() -> None:
    """等本进程的任务都跑完（测试用）。"""
    while _running:
        await asyncio.gather(*list(_running.values()), return_exceptions=True)
