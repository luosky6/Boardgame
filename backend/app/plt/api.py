"""PLT 的路由：健康检查，以及仅在开发 / 测试环境启用的接口。"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text

from app.core import db
from app.core.auth import (
    CurrentPrincipal,
    Principal,
    Reason,
    require_permission,
    require_staff,
)
from app.core.db import DbSession
from app.plt.service import (
    audit,
    dicts,
    idempotency,
    llm_price,
    notify,
    notify_rules,
    realtime,
    system,
)

public_router = APIRouter(tags=["health"])
api_router = APIRouter(prefix="/api/v1/plt", tags=["plt"])
Staff = Annotated[Principal, require_staff()]
AuditViewer = Annotated[Principal, require_permission("plt.audit.view")]
ConfigManager = Annotated[Principal, require_permission("plt.config.manage")]
AssistantManager = Annotated[Principal, require_permission("rul.manage")]
IdemKey = Annotated[str, Depends(idempotency.require_key)]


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


@api_router.get(
    "/audit/export",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/csv": {}}}},
)
async def audit_export(
    session: DbSession,
    principal: AuditViewer,
    actor_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    action_prefix: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> PlainTextResponse:
    """审计日志导出 CSV（最多 5000 行，不含变更内容；导出本身记审计）。"""
    body = await audit.export_csv(
        session,
        actor=principal,
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        action_prefix=action_prefix,
        since=since,
        until=until,
    )
    return PlainTextResponse(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit.csv"'},
    )


# ---------- 系统状态（S10b，M-13） ----------


class RetryIn(BaseModel):
    reason: Reason


class RetryOut(BaseModel):
    events: int


@api_router.get("/system")
async def system_status(session: DbSession, _: ConfigManager) -> system.SystemOut:
    """运行环境、适配器、迁移版本、定时任务、事件投递积压。"""
    return await system.status(session)


@api_router.post("/system/events/retry")
async def retry_events(body: RetryIn, session: DbSession, principal: ConfigManager) -> RetryOut:
    """把已放弃（FAILED）的事件全部重新投递（天然幂等：再次执行只处理新的失败）。"""
    return RetryOut(events=await system.retry_failed(session, actor=principal, reason=body.reason))


# ---------- 数据字典（S28c，PLT-12） ----------


@api_router.get(
    "/dicts",
    response_model=dicts.DictsOut,
    responses={304: {"description": "内容没有变化"}},
)
async def dict_list(request: Request, session: DbSession) -> Response:
    """全部状态、类型的名称和颜色（公开：顾客登录前的页面也要用）。带 ETag，没变返回 304。"""
    snap = await dicts.snapshot(session)
    headers = {"ETag": snap.etag, "Cache-Control": "no-cache"}
    known = request.headers.get("if-none-match", "")
    # 反向代理压缩后会把 ETag 改成弱校验（W/ 前缀），比较时忽略
    if snap.etag in [x.strip().removeprefix("W/") for x in known.split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(snap.out.model_dump_json(), media_type="application/json", headers=headers)


@api_router.get("/dicts/manage")
async def dict_manage(session: DbSession, _: ConfigManager) -> list[dicts.DictTypeManage]:
    """维护页用：另含版本、是否内置、是否必须保留。"""
    return await dicts.manage_list(session)


@api_router.post("/dicts/{type_code}/items", status_code=201, response_model=dicts.DictItemManage)
async def dict_create(
    type_code: str,
    body: dicts.DictItemIn,
    session: DbSession,
    principal: ConfigManager,
    key: IdemKey,
) -> JSONResponse:
    """新增一个值；只限可扩展类型（团购平台、采购渠道、维护类型）。"""

    async def do() -> idempotency.Result:
        out = await dicts.create_item(session, type_code, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"plt.dict.create:{principal.actor_id}",
        key=key,
        body={"type": type_code, **body.model_dump()},
        fn=do,
    )


@api_router.put("/dicts/{type_code}/items/{value}", response_model=dicts.DictItemManage)
async def dict_update(
    type_code: str,
    value: str,
    body: dicts.DictItemUpdate,
    session: DbSession,
    principal: ConfigManager,
    key: IdemKey,
) -> JSONResponse:
    """改名称、颜色、排序、启用；键值不能改。"""

    async def do() -> idempotency.Result:
        out = await dicts.update_item(session, type_code, value, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"plt.dict.update:{principal.actor_id}",
        key=key,
        body={"type": type_code, "value": value, **body.model_dump()},
        fn=do,
    )


@api_router.post("/dicts/{type_code}/items/{value}/reset", response_model=dicts.DictItemManage)
async def dict_reset(
    type_code: str,
    value: str,
    body: dicts.DictItemReset,
    session: DbSession,
    principal: ConfigManager,
    key: IdemKey,
) -> JSONResponse:
    """恢复内置默认值。"""

    async def do() -> idempotency.Result:
        out = await dicts.reset_item(session, type_code, value, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"plt.dict.reset:{principal.actor_id}",
        key=key,
        body={"type": type_code, "value": value, **body.model_dump()},
        fn=do,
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


@api_router.get("/notify-rules")
async def get_notify_rules(session: DbSession, _: ConfigManager) -> notify_rules.NotifyRules:
    """群机器人发送哪些工单和异常（M-06「各类阈值」，S28d）。"""
    return await notify_rules.get_rules(session)


@api_router.put("/notify-rules", response_model=notify_rules.NotifyRules)
async def put_notify_rules(
    body: notify_rules.NotifyRules, session: DbSession, principal: ConfigManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await notify_rules.put_rules(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"plt.notify_rules:{principal.actor_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@api_router.get("/llm-price")
async def get_llm_price(session: DbSession, _: AssistantManager) -> llm_price.LlmPrice:
    """模型单价：规则问答和门店助手共用（M-06「桌游助手」，S28d）。"""
    return await llm_price.get_price(session)


@api_router.put("/llm-price", response_model=llm_price.LlmPrice)
async def put_llm_price(
    body: llm_price.LlmPrice, session: DbSession, principal: AssistantManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await llm_price.put_price(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"plt.llm_price:{principal.actor_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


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
