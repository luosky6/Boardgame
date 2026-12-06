"""系统状态（S10b，PLT-04，M-13）：运行环境、适配器、迁移版本、定时任务、事件投递。"""

from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.store import current_store_id
from app.plt.models import JobState, Outbox
from app.plt.service import audit, scheduler

PENDING = "PENDING"
FAILED = "FAILED"


class AdapterOut(BaseModel):
    name: str
    label: str
    impl: str  # mock / 正式实现名


class JobOut(BaseModel):
    name: str
    every_seconds: int | None  # 本进程登记的周期；已不再登记的任务为空
    last_started_at: datetime | None
    last_finished_at: datetime | None
    failed: bool  # 上次是否报错（不返回错误原文）


class OutboxOut(BaseModel):
    pending: int
    oldest_pending_at: datetime | None
    failed: int


class SystemOut(BaseModel):
    app_env: str
    server_time: datetime
    migration: str | None
    adapters: list[AdapterOut]
    jobs: list[JobOut]
    outbox: OutboxOut


def _store_scope():  # type: ignore[no-untyped-def]
    return (Outbox.store_id == current_store_id()) | Outbox.store_id.is_(None)


async def status(session: AsyncSession) -> SystemOut:
    st = get_settings()
    migration = (
        await session.execute(text("SELECT version_num FROM public.alembic_version"))
    ).scalar_one_or_none()
    states = {j.name: j for j in await session.scalars(select(JobState))}
    registered = {j.name: j for j in scheduler.registered_jobs()}
    jobs = []
    for name in sorted(set(states) | set(registered)):
        state, reg = states.get(name), registered.get(name)
        jobs.append(
            JobOut(
                name=name,
                every_seconds=int(reg.every.total_seconds()) if reg else None,
                last_started_at=state.last_started_at if state else None,
                last_finished_at=state.last_finished_at if state else None,
                failed=bool(state and state.last_error),
            )
        )
    pending, oldest = (
        await session.execute(
            select(func.count(), func.min(Outbox.occurred_at)).where(
                Outbox.status == PENDING, _store_scope()
            )
        )
    ).one()
    failed = await session.scalar(
        select(func.count()).select_from(Outbox).where(Outbox.status == FAILED, _store_scope())
    )
    return SystemOut(
        app_env=str(getattr(st.app_env, "value", st.app_env)),
        server_time=clock.now(),
        migration=migration,
        adapters=[
            AdapterOut(name="wechat_auth", label="微信登录", impl=st.wechat_auth_adapter),
            AdapterOut(name="pay", label="支付", impl=st.pay_provider),
            AdapterOut(name="notify", label="消息通知", impl=st.notify_provider),
            AdapterOut(name="group_bot", label="群机器人", impl=st.group_bot_provider),
        ],
        jobs=jobs,
        outbox=OutboxOut(pending=pending, oldest_pending_at=oldest, failed=failed or 0),
    )


async def retry_failed(session: AsyncSession, *, actor: Principal, reason: str) -> int:
    """把已放弃的事件全部放回队列（已经成功的订阅者不会重复执行）。返回条数。"""
    result = await session.execute(
        update(Outbox)
        .where(Outbox.status == FAILED, _store_scope())
        .values(status=PENDING, attempts=0, next_attempt_at=clock.now(), last_error=None)
    )
    n = int(result.rowcount or 0)  # type: ignore[attr-defined]
    await audit.record(
        session,
        actor=actor,
        action="plt.outbox.retry",
        target_type="outbox",
        target_id="FAILED",
        reason=reason,
        after={"events": n},
    )
    return n
