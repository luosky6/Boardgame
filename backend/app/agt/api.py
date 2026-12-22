"""AGT 的路由（/api/v1/agt）。"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.agt.schemas import AgtHome, AgtSettings, CardDecision, CardReport, Runs, TurnIn, TurnOut
from app.agt.service import cards, loop, runs, settings
from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/agt", tags=["agt"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Admin = Annotated[Principal, require_permission("rul.manage")]


def _network(request: Request) -> str:
    """来源地址，只用来区分没登录的访客。取 X-Forwarded-For 的最后一个（Nginx 加的）。"""
    if forwarded := request.headers.get("x-forwarded-for"):
        return forwarded.rsplit(",", 1)[-1].strip()
    return request.client.host if request.client else ""


@router.post("/turns")
async def turns(
    body: TurnIn,
    request: Request,
    session: DbSession,
    principal: OptionalPrincipal,
    key: IdemKey,
) -> TurnOut:
    """一轮提问（基础查询、规则问答或门店助手）。可能要等模型几十秒，
    所以先结束鉴权用的事务、归还连接；turn 自己管理事务。

    重复提交：已完成返回原结果，还在处理返回 409 AGT_BUSY。不写 PLT 的幂等记录（那里会留下原文）。
    """
    await session.commit()
    return await loop.turn(body, principal, network=_network(request), key=key)


@router.get("/home")
async def home(
    request: Request, session: DbSession, principal: OptionalPrincipal, visitor: str = ""
) -> AgtHome:
    """能不能自由提问、今天的额度是否用完（不给金额）。"""
    await session.commit()
    return await loop.home(principal, network=_network(request), visitor=visitor[:64])


@router.get("/settings")
async def get_settings(session: DbSession, _: Admin) -> AgtSettings:
    return await settings.get_settings(session)


@router.put("/settings", response_model=AgtSettings)
async def put_settings(
    body: AgtSettings, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await settings.put_settings(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"agt.settings:{principal.actor_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.get("/runs")
async def list_runs(session: DbSession, _: Admin, day: date | None = None) -> Runs:
    return await runs.list_runs(session, day)


# ---------- 待确认卡片（S27b）----------
# 状态转换本身幂等（再确认返回同样的参数、再取消不变），不另写幂等记录。
# 真正的执行由客户端用卡片编号作幂等键调用原接口。


@router.post("/cards/{card_id}/confirm")
async def confirm_card(
    card_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> CardDecision:
    """核对卡片（本人、未取消、未过期、仍有权限），交还原接口要用的参数。"""
    return await cards.confirm(session, card_id, principal)


@router.post("/cards/{card_id}/cancel")
async def cancel_card(
    card_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> CardDecision:
    return await cards.cancel(session, card_id, principal)


@router.post("/cards/{card_id}/result", status_code=204)
async def report_card(
    card_id: uuid.UUID, body: CardReport, session: DbSession, principal: CurrentPrincipal
) -> None:
    """客户端报告原接口的结果（成功或错误码），只用于运行记录。"""
    await cards.report(session, card_id, body, principal)
