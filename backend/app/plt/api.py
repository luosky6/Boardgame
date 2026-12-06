"""PLT 的路由：健康检查，以及仅在开发 / 测试环境启用的接口。"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text

from app.core import db
from app.core.auth import CurrentPrincipal, Principal, require_permission, require_staff
from app.core.db import DbSession
from app.plt.service import audit, notify, realtime

public_router = APIRouter(tags=["health"])
api_router = APIRouter(prefix="/api/v1/plt", tags=["plt"])
Staff = Annotated[Principal, require_staff()]


def _head_revision() -> str | None:
    cfg = Config("alembic.ini")
    return ScriptDirectory.from_config(cfg).get_current_head()


@public_router.get("/health")
async def health() -> dict[str, str]:
    """进程存活。"""
    return {"status": "ok"}


@public_router.get("/ready", responses={503: {"description": "数据库不可用或迁移不是最新"}})
async def ready() -> Any:
    """数据库可连接，并且迁移已经是最新版本。"""
    try:
        async with db.get_engine().connect() as conn:
            current = (
                await conn.execute(text("SELECT version_num FROM public.alembic_version"))
            ).scalar_one_or_none()
    except Exception:  # noqa: BLE001 — 任何数据库错误都视为未就绪
        return JSONResponse(status_code=503, content={"status": "unavailable", "db": "down"})
    head = _head_revision()
    if current != head:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "db": "up", "migration": "outdated"},
        )
    return {"status": "ok", "db": "up", "migration": "latest"}


@api_router.get("/ping")
async def ping(principal: CurrentPrincipal) -> dict[str, str]:
    """需要鉴权的探活接口，用于验证鉴权占位依赖。"""
    return {"status": "ok", "actor_type": principal.actor_type}


@api_router.get("/audit", dependencies=[require_permission("plt.audit.view")])
async def audit_log(
    session: DbSession,
    actor_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    action_prefix: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before_id: uuid.UUID | None = None,
) -> list[audit.AuditEntry]:
    """审计日志查询（PLT-01）。"""
    return await audit.query(
        session,
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        action_prefix=action_prefix,
        since=since,
        until=until,
        limit=limit,
        before_id=before_id,
    )


# ---------- 通知中心（S8a spec §5） ----------


class NotificationOut(BaseModel):
    id: uuid.UUID
    template: str
    title: str
    payload: dict[str, Any]
    created_at: datetime
    read: bool


class UnreadOut(BaseModel):
    count: int


@api_router.get("/notifications")
async def notifications(session: DbSession, principal: Staff) -> list[NotificationOut]:
    """店员站内通知（最近 7 天、最多 50 条），新的在前。"""
    assert principal.staff_id is not None
    rows = await notify.list_for_staff(session, principal.staff_id)
    return [NotificationOut(**r) for r in rows]


@api_router.get("/notifications/unread-count")
async def unread(session: DbSession, principal: Staff) -> UnreadOut:
    assert principal.staff_id is not None
    return UnreadOut(count=await notify.unread_count(session, principal.staff_id))


@api_router.post("/notifications/read", status_code=204)
async def mark_read(session: DbSession, principal: Staff) -> None:
    """全部标为已读（打开消息中心时调用；天然幂等，不要求幂等键）。"""
    assert principal.staff_id is not None
    await notify.mark_read(session, principal.staff_id)


HEARTBEAT_SECONDS = 15.0


async def signal_stream(
    request: Request | None = None, heartbeat: float = HEARTBEAT_SECONDS
) -> AsyncIterator[str]:
    """SSE 内容：先给 retry，然后每个变化信号一条 `event: change`，空闲时发注释行保活。"""
    yield "retry: 3000\n\n"
    async with realtime.listen() as q:
        while True:
            if request is not None and await request.is_disconnected():
                return
            try:
                kind = await asyncio.wait_for(q.get(), timeout=heartbeat)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            yield f"event: change\ndata: {kind}\n\n"


@api_router.get("/stream", response_class=StreamingResponse)
async def stream(request: Request, _: Staff) -> StreamingResponse:
    """实时变化信号（SSE，店员）：data 是 board / tickets / exceptions / notifications，
    客户端收到后重新拉对应接口。"""
    return StreamingResponse(
        signal_stream(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
