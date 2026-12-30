"""RUL 的路由（/api/v1/rul）。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession, UnitOfWork
from app.gam.service import MatchOut
from app.plt.service import idempotency
from app.rul.schemas import (
    BasicHome,
    BasicOut,
    BasicQueryIn,
    BasicSettings,
    FeedbackHandle,
    FeedbackHandled,
    FeedbackRow,
    FigureEdit,
    KbDetail,
    KbRow,
    LessonAt,
    LessonCheckOut,
    LessonEdit,
    LessonEventIn,
    LessonOrder,
    LessonPathIn,
    LessonPathOut,
    LessonPreview,
    LessonUnitOut,
    LookupIn,
    LookupOut,
    OriginsEdit,
    PatchEdit,
    QuestionsEdit,
    RolesEdit,
    RuleArtIn,
    RuleArtOut,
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
    SectionEdit,
    SynonymsEdit,
    TestIn,
    TestReview,
    TitleRules,
)
from app.rul.score import ScoreInput, ScoreResult
from app.rul.score_schemas import (
    ScoreMatchIn,
    ScorePhotoIn,
    ScorePhotoOut,
    SheetOut,
    SheetRow,
)
from app.rul.service import art, basic, kb, lesson, library, lookup, score_sheets, settings, sources
from app.rul.service import ask as service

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


@router.post("/lookup/{edition_id}")
async def lookup_rules(
    edition_id: uuid.UUID, body: LookupIn, session: DbSession, principal: CurrentPrincipal
) -> LookupOut:
    """按名称查讲解、说明和规则书条目（S53）。不调用模型；用 POST，查询的词不进访问日志。"""
    return await lookup.lookup(session, edition_id, body, principal=principal)


@router.post("/lessons/{edition_id}/path")
async def lesson_path(
    edition_id: uuid.UUID, body: LessonPathIn, session: DbSession, principal: CurrentPrincipal
) -> LessonPathOut:
    """本桌的讲解目录（S31），不含正文、不调用模型。players 为空时按这张桌的登记预填。"""
    return await lesson.path(session, edition_id, body, principal=principal)


@router.post("/lessons/{edition_id}/units/{unit_id}")
async def lesson_unit(
    edition_id: uuid.UUID,
    unit_id: uuid.UUID,
    body: LessonPathIn,
    session: DbSession,
    principal: CurrentPrincipal,
) -> LessonUnitOut:
    """一个单元的正文；条件和确认状态重新检查。"""
    return await lesson.unit(session, edition_id, unit_id, body, principal=principal)


@router.post("/lessons/{edition_id}/units/{unit_id}/events", status_code=204)
async def lesson_event(
    edition_id: uuid.UUID,
    unit_id: uuid.UUID,
    body: LessonEventIn,
    session: DbSession,
    principal: CurrentPrincipal,
) -> None:
    """看了例子、请了店员：只加次数，不记是谁。"""
    await lesson.record(session, edition_id, unit_id, body, body.event, principal=principal)


# ---------- 按桌游算分（S35） ----------


@router.get("/sheets")
async def sheets(session: DbSession, _: Admin) -> list[SheetRow]:
    return await score_sheets.listed(session)


@router.get("/me/sheets")
async def my_sheets(session: DbSession, _: CurrentPrincipal) -> list[uuid.UUID]:
    """哪些桌游版本可以算分（§4.4）：离桌后看"玩过的桌游"时用，不要求在桌。"""
    if not (await settings.get_settings(session)).enabled:
        return []
    return sorted(await score_sheets.available(session))


@router.get("/sheets/{edition_id}")
async def sheet(
    edition_id: uuid.UUID,
    session: DbSession,
    principal: CurrentPrincipal,
    table_id: uuid.UUID | None = None,
    seat_id: uuid.UUID | None = None,
) -> SheetOut:
    """这款桌游的计分表；table_id 只对店员有效，seat_id 是给哪次到店登分（§4.4）。"""
    return await score_sheets.get(
        session, edition_id, principal=principal, table_id=table_id, visit=seat_id
    )


@router.post("/sheets/{sheet_id}/score")
async def sheet_score(
    sheet_id: uuid.UUID,
    body: ScoreInput,
    session: DbSession,
    principal: CurrentPrincipal,
    seat_id: uuid.UUID | None = None,
) -> ScoreResult:
    """算一次总分、名次和平局，不写数据库。"""
    return await score_sheets.calculate(session, sheet_id, body, principal=principal, visit=seat_id)


@router.post("/sheets/{sheet_id}/photo")
async def sheet_photo(
    sheet_id: uuid.UUID, body: ScorePhotoIn, session: DbSession, principal: CurrentPrincipal
) -> ScorePhotoOut:
    """拍照识别一位玩家的数量（预留，现在返回 409 RUL_PHOTO_OFF）。"""
    return await score_sheets.read_photo(session, sheet_id, body, principal=principal)


@router.post("/sheets/{sheet_id}/match", response_model=MatchOut, status_code=201)
async def sheet_match(
    sheet_id: uuid.UUID,
    body: ScoreMatchIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    """重新算一遍，存到我的对局；选中的同桌顾客也写上得分和胜负。"""

    async def do() -> idempotency.Result:
        out = await score_sheets.save_match(session, sheet_id, body, principal=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=f"rul.sheet.match:{principal.actor_id}",
        key=key,
        body={"sheet_id": str(sheet_id), **body.model_dump(mode="json")},
        fn=do,
    )


@router.post("/sheets/{sheet_id}/publish", response_model=list[SheetRow])
async def sheet_publish(
    sheet_id: uuid.UUID, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    """发布，或复核后恢复。"""

    async def do() -> idempotency.Result:
        await score_sheets.publish(session, sheet_id, actor=principal)
        return 200, [x.model_dump(mode="json") for x in await score_sheets.listed(session)]

    return await idempotency.respond(
        session,
        scope=f"rul.sheet.publish:{principal.actor_id}",
        key=key,
        body={"sheet_id": str(sheet_id)},
        fn=do,
    )


@router.post("/sheets/{sheet_id}/disable", response_model=list[SheetRow])
async def sheet_disable(
    sheet_id: uuid.UUID, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    """停用：顾客不再看到"算分"。"""

    async def do() -> idempotency.Result:
        await score_sheets.disable(session, sheet_id, actor=principal)
        return 200, [x.model_dump(mode="json") for x in await score_sheets.listed(session)]

    return await idempotency.respond(
        session,
        scope=f"rul.sheet.disable:{principal.actor_id}",
        key=key,
        body={"sheet_id": str(sheet_id)},
        fn=do,
    )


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


# ---------- 规则库维护（S24c）----------
# 改草稿的接口都返回改完后的整份内容


@router.get("/kbs")
async def kb_list(session: DbSession, _: Admin) -> list[KbRow]:
    return await library.list_kbs(session)


@router.get("/kbs/{kb_id}")
async def kb_detail(kb_id: uuid.UUID, session: DbSession, _: Admin) -> KbDetail:
    return await library.detail(session, kb_id)


@router.delete("/kbs/{kb_id}", status_code=204)
async def kb_delete(kb_id: uuid.UUID, session: DbSession, principal: Admin) -> None:
    await library.drop(session, kb_id, actor=principal)


@router.post("/kbs/{kb_id}/copy", response_model=KbRow)
async def kb_copy(
    kb_id: uuid.UUID, session: DbSession, principal: Admin, key: IdemKey
) -> JSONResponse:
    """复制成新草稿；已发布的要改时先复制。只返回概要，幂等记录里不留规则原文。"""

    async def do() -> idempotency.Result:
        new = await library.copy(session, kb_id, actor=principal)
        return 200, (await library.row(session, new)).model_dump(mode="json")

    return await idempotency.respond(
        session, scope=f"rul.kb.copy:{principal.staff_id}", key=key, body=str(kb_id), fn=do
    )


@router.post("/kbs/{kb_id}/publish")
async def kb_publish(kb_id: uuid.UUID, session: DbSession, principal: Admin) -> KbDetail:
    """发布草稿，旧版退役。重复提交返回 409（已经不是草稿）。"""
    await library.publish(session, kb_id, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/sections/{code}")
async def kb_section(
    kb_id: uuid.UUID, code: str, body: SectionEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await library.edit_section(session, kb_id, code, body, actor=principal)
    return await library.detail(session, kb_id)


@router.post("/kbs/{kb_id}/patches")
async def kb_patch_add(
    kb_id: uuid.UUID, body: PatchEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await library.save_patch(session, kb_id, None, body, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/patches/{code}")
async def kb_patch_save(
    kb_id: uuid.UUID, code: str, body: PatchEdit, session: DbSession, principal: Admin
) -> KbDetail:
    """改文字或确认；保存即店员确认。"""
    await library.save_patch(session, kb_id, code, body, actor=principal)
    return await library.detail(session, kb_id)


@router.delete("/kbs/{kb_id}/patches/{code}")
async def kb_patch_delete(
    kb_id: uuid.UUID, code: str, session: DbSession, principal: Admin
) -> KbDetail:
    await library.drop_patch(session, kb_id, code, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/synonyms")
async def kb_synonyms(
    kb_id: uuid.UUID, body: SynonymsEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await library.put_synonyms(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/questions")
async def kb_questions(
    kb_id: uuid.UUID, body: QuestionsEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await library.put_questions(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.get(
    "/kbs/{kb_id}/figures/{figure_id}/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def kb_figure_image(
    kb_id: uuid.UUID, figure_id: uuid.UUID, session: DbSession, _: Admin
) -> Response:
    """没读到的图表的截图，给店长对照。"""
    return Response(await library.figure_image(session, kb_id, figure_id), media_type="image/jpeg")


@router.post("/kbs/{kb_id}/figures/{figure_id}")
async def kb_figure(
    kb_id: uuid.UUID, figure_id: uuid.UUID, body: FigureEdit, session: DbSession, principal: Admin
) -> KbDetail:
    """补录成新小节，或标为不用补录。"""
    await library.handle_figure(session, kb_id, figure_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.post("/kbs/{kb_id}/figures/{figure_id}/read")
async def kb_figure_read(kb_id: uuid.UUID, figure_id: uuid.UUID, principal: Admin) -> KbDetail:
    """识别这一处图片的文字，当作补录的草稿；按一页计费。"""
    await library.read_figure(kb_id, figure_id, actor=principal)
    async with UnitOfWork() as session:
        return await library.detail(session, kb_id)


@router.post("/kbs/{kb_id}/lesson")
async def kb_lesson_add(
    kb_id: uuid.UUID, body: LessonEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await lesson.save(session, kb_id, None, body, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/lesson/{step_id}")
async def kb_lesson_save(
    kb_id: uuid.UUID, step_id: uuid.UUID, body: LessonEdit, session: DbSession, principal: Admin
) -> KbDetail:
    """改一个讲解单元；保存即确认，内容不变也可以用来确认。"""
    await lesson.save(session, kb_id, step_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.delete("/kbs/{kb_id}/lesson/{step_id}")
async def kb_lesson_delete(
    kb_id: uuid.UUID, step_id: uuid.UUID, session: DbSession, principal: Admin
) -> KbDetail:
    await lesson.drop(session, kb_id, step_id, actor=principal)
    return await library.detail(session, kb_id)


@router.get("/kbs/{kb_id}/art")
async def kb_art(kb_id: uuid.UUID, session: DbSession, _: Admin) -> list[RuleArtOut]:
    """这个桌游版本的讲解图片素材（S31 §4a）。"""
    return await art.listed(session, await art.load_kb(session, kb_id))


@router.put("/kbs/{kb_id}/art")
async def kb_art_put(
    kb_id: uuid.UUID, body: RuleArtIn, session: DbSession, principal: Admin
) -> list[RuleArtOut]:
    """上传一张素材，同名的替换；重复提交结果相同。"""
    kb = await art.load_kb(session, kb_id)
    await art.put(session, kb.store_id, kb.edition_id, body, actor=principal)
    return await art.listed(session, kb)


@router.delete("/kbs/{kb_id}/art")
async def kb_art_drop(
    kb_id: uuid.UUID,
    name: Annotated[str, Query(max_length=12)],
    session: DbSession,
    principal: Admin,
) -> list[RuleArtOut]:
    kb = await art.load_kb(session, kb_id)
    await art.drop(session, kb, name, actor=principal)
    return await art.listed(session, kb)


@router.put("/kbs/{kb_id}/lesson-order")
async def kb_lesson_order(
    kb_id: uuid.UUID, body: LessonOrder, session: DbSession, principal: Admin
) -> KbDetail:
    await lesson.put_order(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/roles")
async def kb_roles(
    kb_id: uuid.UUID, body: RolesEdit, session: DbSession, principal: Admin
) -> KbDetail:
    await lesson.put_roles(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.post("/kbs/{kb_id}/lesson-preview")
async def kb_lesson_preview(
    kb_id: uuid.UUID, body: LessonAt, session: DbSession, _: Admin
) -> LessonPreview:
    """按人数、扩展和角色预览：和顾客端用同一个函数选单元，包括没确认的。"""
    return await lesson.preview(session, kb_id, body)


@router.get("/kbs/{kb_id}/lesson-check")
async def kb_lesson_check(kb_id: uuid.UUID, session: DbSession, _: Admin) -> LessonCheckOut:
    """各种人数和扩展的缺项、使用次数、学完测试。"""
    return await lesson.check(session, kb_id)


@router.put("/kbs/{kb_id}/origins")
async def kb_origins(
    kb_id: uuid.UUID, body: OriginsEdit, session: DbSession, principal: Admin
) -> KbDetail:
    """给一批段落标来历；测试结果仍有效。"""
    await library.put_origins(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.post("/kbs/{kb_id}/tests")
async def kb_test_add(
    kb_id: uuid.UUID, body: TestIn, session: DbSession, principal: Admin
) -> KbDetail:
    await library.add_test(session, kb_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.delete("/kbs/{kb_id}/tests/{test_id}")
async def kb_test_delete(
    kb_id: uuid.UUID, test_id: uuid.UUID, session: DbSession, principal: Admin
) -> KbDetail:
    await library.drop_test(session, kb_id, test_id, actor=principal)
    return await library.detail(session, kb_id)


@router.put("/kbs/{kb_id}/tests/{test_id}/review")
async def kb_test_review(
    kb_id: uuid.UUID, test_id: uuid.UUID, body: TestReview, session: DbSession, principal: Admin
) -> KbDetail:
    """店长看过一道题；grade 为空表示同意模型的判定。"""
    await library.review(session, kb_id, test_id, body, actor=principal)
    return await library.detail(session, kb_id)


@router.get("/feedback")
async def feedback_list(session: DbSession, _: Admin) -> list[FeedbackRow]:
    """还没处理的"答得不对"，不含提问人。"""
    return await library.feedback(session)


@router.post("/feedback/{message_id}")
async def feedback_handle(
    message_id: uuid.UUID, body: FeedbackHandle, session: DbSession, principal: Admin
) -> FeedbackHandled:
    return await library.handle(session, message_id, body.test, actor=principal)


# ---------- 基础查询（S26，公开）----------


@router.get("/basic")
async def basic_home(session: DbSession, principal: OptionalPrincipal) -> BasicHome:
    """首页入口和对话页开场：能查哪几类、快捷项、现在能不能问规则。不需要登录。"""
    return await basic.home(session, principal)


@router.get("/basic/titles/{title_id}")
async def title_rules(
    title_id: uuid.UUID, session: DbSession, principal: OptionalPrincipal
) -> TitleRules:
    """桌游详情（C-03）：这款能不能问规则、初次教学。不需要登录，不含规则内容。"""
    return await basic.title_rules(session, title_id, principal)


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
