"""RUL 的路由（/api/v1/rul）。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.plt.service import idempotency
from app.rul.schemas import (
    BasicHome,
    BasicOut,
    BasicQueryIn,
    BasicSettings,
    RuleAskIn,
    RuleChatOut,
    RuleEntry,
    RuleFeedbackIn,
    RuleGames,
    RuleMessageOut,
    RuleSourceIn,
    RuleSourceOut,
    RulSettings,
    RulStatus,
)
from app.rul.service import ask as service
from app.rul.service import basic, kb, settings, sources

router = APIRouter(prefix="/api/v1/rul", tags=["rul"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Admin = Annotated[Principal, require_permission("rul.manage")]


@router.get("/games")
async def games(
    session: DbSession, principal: CurrentPrincipal, table_id: uuid.UUID | None = None
) -> RuleGames:
    """可以问的桌游；table_id 只对店员有效。enabled=false 或列表为空时前端不显示入口。"""
    return await kb.list_games(session, principal, table_id)


@router.post("/ask")
async def ask(
    body: RuleAskIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> RuleMessageOut:
    """问一个问题。要等模型几秒，所以先结束鉴权用的事务、归还连接；ask 自己管理事务。

    重复提交：已完成返回原结果，还在处理返回 409 RUL_IN_PROGRESS。
    """
    await session.commit()
    return await service.ask(body, principal=principal, key=key)


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> RuleChatOut:
    return await service.get_session_out(session, session_id, principal=principal)


@router.post("/messages/{message_id}/feedback")
async def feedback(
    message_id: uuid.UUID,
    body: RuleFeedbackIn,
    session: DbSession,
    principal: CurrentPrincipal,
    _: IdemKey,
) -> RuleMessageOut:
    """反馈只是把状态设成某个值，重复提交结果相同，所以不写 PLT 的幂等记录：
    那里会留下问答原文，注销和到期清理都删不到。"""
    return await service.feedback(session, message_id, body, principal=principal)


@router.get("/messages/{message_id}/entries")
async def entries(
    message_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> list[RuleEntry]:
    """这条回答依据的规则条目全文。只能看自己的回答。"""
    return await service.entries(session, message_id, principal=principal)


@router.get("/settings")
async def get_settings(session: DbSession, _: Admin) -> RulSettings:
    return await settings.get_settings(session)


@router.put("/settings", response_model=RulSettings)
async def put_settings(
    body: RulSettings, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await settings.put_settings(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"rul.settings:{principal.actor_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.get("/status")
async def status(session: DbSession, _: Admin) -> RulStatus:
    return await service.status(session)


# ---------- 规则来源（S27f）----------


@router.get("/sources")
async def list_sources(session: DbSession, _: Admin) -> list[RuleSourceOut]:
    return await sources.list_sources(session)


@router.post("/sources")
async def save_source(
    body: RuleSourceIn, session: DbSession, principal: Admin, _: IdemKey
) -> RuleSourceOut:
    """保存一个来源，可能要下载几十秒，所以先归还连接；save 自己管理事务。

    同一作品的同一网址只有一份，重复提交返回已有的那份，不另写幂等记录。
    """
    await session.commit()
    return await sources.save(body, actor=principal)


@router.get(
    "/sources/{source_id}/file",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def source_file(source_id: uuid.UUID, session: DbSession, _: Admin) -> FileResponse:
    path, name = await sources.file_of(session, source_id)
    return FileResponse(path, media_type="application/pdf", filename=name)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: uuid.UUID, session: DbSession, principal: Admin) -> None:
    await session.commit()
    await sources.remove(source_id, actor=principal)


# ---------- 基础查询（S26，公开）----------


@router.get("/basic")
async def basic_home(session: DbSession, principal: OptionalPrincipal) -> BasicHome:
    """首页入口和对话页开场：能查哪几类、快捷项、现在能不能问规则。不需要登录。"""
    return await basic.home(session, principal)


def _network(request: Request) -> str:
    """来源地址，只用来限频率。取 X-Forwarded-For 的最后一个：那是 Nginx 自己加的，
    前面的由客户端填写，可以伪造（request.client 取的是第一个，不能用）。"""
    if forwarded := request.headers.get("x-forwarded-for"):
        return forwarded.rsplit(",", 1)[-1].strip()
    return request.client.host if request.client else ""


@router.post("/basic/query")
async def basic_query(
    body: BasicQueryIn, request: Request, session: DbSession, principal: OptionalPrincipal
) -> BasicOut:
    """只读查询，不调用模型、不保存内容。用 POST 是为了不让输入的文字出现在地址里。"""
    return await basic.query(session, body, principal=principal, network=_network(request))


@router.get("/basic/settings")
async def get_basic_settings(session: DbSession, _: Admin) -> BasicSettings:
    return await basic.get_basic_settings(session)


@router.put("/basic/settings", response_model=BasicSettings)
async def put_basic_settings(
    body: BasicSettings, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await basic.put_basic_settings(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"rul.basic:{principal.actor_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
