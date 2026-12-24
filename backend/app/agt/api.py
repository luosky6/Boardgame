"""AGT 的路由（/api/v1/agt）。"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.agt.schemas import (
    AgtHome,
    AgtSettings,
    CardDecision,
    CardReport,
    RuleBookIn,
    RuleBuildIn,
    RuleTestIn,
    Runs,
    TurnIn,
    TurnOut,
    WbEntryOut,
    WbFileOut,
    WbHoldIn,
    WbHoldOut,
    WbJobOut,
    WbSessionIn,
    WbSessionOut,
    WbSessionPatch,
    WbTurnIn,
    WbTurnOut,
    WbUsage,
)
from app.agt.service import cards, files, jobs, loop, rulekb, runs, settings, workbench
from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.plt.service import idempotency
from app.rul.service import BookChoice

router = APIRouter(prefix="/api/v1/agt", tags=["agt"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Admin = Annotated[Principal, require_permission("rul.manage")]
Bench = Annotated[Principal, require_permission("agt.workbench")]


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


# ---------- 店长工作台（S27d）----------


@router.get("/wb/sessions")
async def wb_sessions(
    session: DbSession, principal: Bench, q: str = "", archived: bool = False
) -> list[WbSessionOut]:
    return await workbench.list_sessions(session, principal, q=q[:40], archived=archived)


@router.post("/wb/sessions", status_code=201)
async def wb_create(body: WbSessionIn, session: DbSession, principal: Bench) -> WbSessionOut:
    return await workbench.create_session(session, principal, body.title)


@router.patch("/wb/sessions/{sid}")
async def wb_patch(
    sid: uuid.UUID, body: WbSessionPatch, session: DbSession, principal: Bench
) -> WbSessionOut:
    return await workbench.patch_session(
        session, sid, principal, title=body.title, archived=body.archived
    )


@router.delete("/wb/sessions/{sid}", status_code=204)
async def wb_delete(sid: uuid.UUID, session: DbSession, principal: Bench) -> None:
    await workbench.delete_session(session, sid, principal)


@router.post("/wb/sessions/{sid}/hold")
async def wb_hold(
    sid: uuid.UUID, body: WbHoldIn, session: DbSession, principal: Bench
) -> WbHoldOut:
    """占用会话（页面每 20 秒续一次）；别的窗口正在用时返回 mine=false，页面只读。"""
    return await workbench.hold(session, sid, principal, window=body.window, force=body.force)


@router.post("/wb/sessions/{sid}/release", status_code=204)
async def wb_release(sid: uuid.UUID, body: WbHoldIn, session: DbSession, principal: Bench) -> None:
    await workbench.release(session, sid, principal, body.window)


@router.get("/wb/sessions/{sid}/entries")
async def wb_entries(
    sid: uuid.UUID, session: DbSession, principal: Bench, after: int = 0
) -> list[WbEntryOut]:
    return await workbench.entries(session, sid, principal, after=after)


@router.post("/wb/sessions/{sid}/turns", status_code=202)
async def wb_turn(
    sid: uuid.UUID, body: WbTurnIn, session: DbSession, principal: Bench, key: IdemKey
) -> WbTurnOut:
    """新建一轮，立刻返回编号；过程用 /wb/turns/{id}/events 看。同一幂等键返回原来那一轮。"""
    turn_id = await workbench.start_turn(
        session, sid, principal, text=body.text, window=body.window, key=key
    )
    return WbTurnOut(turn_id=turn_id)


@router.get(
    "/wb/turns/{turn_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def wb_events(
    turn_id: uuid.UUID, session: DbSession, principal: Bench, after: int = 0
) -> StreamingResponse:
    """SSE：先补 seq > after 的条目，再推 delta（回答片段）、step（工具开始）、entry、done。"""
    gen = await workbench.events(session, turn_id, principal, after=after)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/wb/turns/{turn_id}/stop", status_code=204)
async def wb_stop(turn_id: uuid.UUID, session: DbSession, principal: Bench) -> None:
    await workbench.stop_turn(session, turn_id, principal)


@router.get("/wb/usage")
async def wb_usage(session: DbSession, principal: Bench) -> WbUsage:
    return await workbench.usage(session, principal)


# 文件：请求体就是文件本身（不用 multipart，免得多一个依赖），文件名放在查询参数


@router.post(
    "/wb/sessions/{sid}/files",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def wb_upload(
    sid: uuid.UUID, request: Request, session: DbSession, principal: Bench, name: str
) -> WbFileOut:
    """上传一个文件（≤ 设置里的大小上限；jpg、png、webp、pdf、xlsx、xls、csv）。"""
    row = await files.upload(session, sid, principal, name=name, body=request.stream())
    return WbFileOut.model_validate(row, from_attributes=True)


@router.get("/wb/sessions/{sid}/files")
async def wb_files(sid: uuid.UUID, session: DbSession, principal: Bench) -> list[WbFileOut]:
    await workbench.own(session, sid, principal)
    rows = await files.list_files(session, sid)
    return [WbFileOut.model_validate(r, from_attributes=True) for r in rows]


@router.get(
    "/wb/files/{fid}",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def wb_download(fid: uuid.UUID, session: DbSession, principal: Bench) -> FileResponse:
    row = await files.mine(session, fid, principal)
    return FileResponse(files.path_of(row), media_type=row.mime, filename=row.name)


@router.delete("/wb/files/{fid}", status_code=204)
async def wb_delete_file(fid: uuid.UUID, session: DbSession, principal: Bench) -> None:
    row = await files.mine(session, fid, principal)
    await files.remove(session, row)


# ---------- 工作台后台任务 ----------


@router.get("/wb/jobs")
async def wb_jobs(session: DbSession, principal: Bench) -> list[WbJobOut]:
    """本人的后台任务（最近 50 个）。页面每 10 秒取一次，完成未看的提醒。"""
    return await jobs.list_jobs(session, principal)


@router.post("/wb/jobs/{jid}/retry")
async def wb_job_retry(jid: uuid.UUID, session: DbSession, principal: Bench) -> WbJobOut:
    out = await jobs.retry(session, jid, principal)
    await session.commit()
    await jobs.kick()
    return out


@router.post("/wb/jobs/{jid}/cancel")
async def wb_job_cancel(jid: uuid.UUID, session: DbSession, principal: Bench) -> WbJobOut:
    return await jobs.cancel(session, jid, principal)


@router.post("/wb/jobs/{jid}/seen")
async def wb_job_seen(jid: uuid.UUID, session: DbSession, principal: Bench) -> WbJobOut:
    return await jobs.seen(session, jid, principal)


# ---------- 规则书建库（S24c）----------


@router.post("/wb/rule-builds", response_model=WbJobOut)
async def wb_rule_build(
    body: RuleBuildIn, session: DbSession, principal: Bench, _: Admin, key: IdemKey
) -> JSONResponse:
    """确认建库卡片后调用（幂等键 = 卡片编号）：登记上传的 PDF，开始后台建库。结果是草稿。"""

    async def do() -> idempotency.Result:
        return 200, (await rulekb.start_build(session, body, principal)).model_dump(mode="json")

    out = await idempotency.respond(
        session,
        scope=f"agt.rule_build:{principal.staff_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    await session.commit()
    await jobs.kick()
    return out


@router.get("/wb/jobs/{jid}/rule-book")
async def wb_rule_book(
    jid: uuid.UUID, session: DbSession, principal: Bench, _: Admin
) -> BookChoice:
    """同时选了中文和外文规则书时，两份的差别（S29）。"""
    return await rulekb.book_choice(session, jid, principal)


@router.post("/wb/jobs/{jid}/rule-book")
async def wb_pick_rule_book(
    jid: uuid.UUID, body: RuleBookIn, session: DbSession, principal: Bench, _: Admin
) -> WbJobOut:
    """选定用哪一份规则书，接着建库。"""
    out = await rulekb.pick_book(session, jid, body.book, principal)
    await session.commit()
    await jobs.kick()
    return out


@router.post("/wb/rule-tests", response_model=WbJobOut)
async def wb_rule_test(
    body: RuleTestIn, session: DbSession, principal: Bench, _: Admin, key: IdemKey
) -> JSONResponse:
    """重新测试一份规则库草稿（后台任务）。"""

    async def do() -> idempotency.Result:
        job = await rulekb.start_test(session, body.kb_id, principal)
        return 200, job.model_dump(mode="json")

    out = await idempotency.respond(
        session,
        scope=f"agt.rule_test:{principal.staff_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    await session.commit()
    await jobs.kick()
    return out


@router.post("/wb/rule-lessons", response_model=WbJobOut)
async def wb_rule_lesson(
    body: RuleTestIn, session: DbSession, principal: Bench, _: Admin, key: IdemKey
) -> JSONResponse:
    """给一份规则库起草讲解并做学完测试（后台任务，S24b、S31）。"""

    async def do() -> idempotency.Result:
        job = await rulekb.start_lesson(session, body.kb_id, principal)
        return 200, job.model_dump(mode="json")

    out = await idempotency.respond(
        session,
        scope=f"agt.rule_lesson:{principal.staff_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    await session.commit()
    await jobs.kick()
    return out


@router.post("/wb/rule-quizzes", response_model=WbJobOut)
async def wb_rule_quiz(
    body: RuleTestIn, session: DbSession, principal: Bench, _: Admin, key: IdemKey
) -> JSONResponse:
    """学完会不会：只看开局前的讲解作答（后台任务，S31）。"""

    async def do() -> idempotency.Result:
        job = await rulekb.start_lesson(session, body.kb_id, principal, quiz=True)
        return 200, job.model_dump(mode="json")

    out = await idempotency.respond(
        session,
        scope=f"agt.rule_quiz:{principal.staff_id}",
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    await session.commit()
    await jobs.kick()
    return out
