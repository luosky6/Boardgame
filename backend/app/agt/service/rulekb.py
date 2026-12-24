"""规则书建库（S24c，AGT-10）：出卡片、登记上传的 PDF、安排后台任务。流程本身在 RUL。"""

import uuid
from dataclasses import asdict
from typing import Annotated, Any

from pydantic import Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.schemas import RuleBuildDoc, RuleBuildIn, WbJobOut
from app.agt.service import files, jobs
from app.agt.service.rulefind import NO_TITLE
from app.agt.service.tools import Ctx, Result, _Args, _propose
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam import service as gam
from app.rul import service as rul

PDF_MIME = "application/pdf"


class RuleKbArgs(_Args):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] = (
        Field(description="桌游在本店库里的名称，照店长说的写")
    )


async def _look(path: Any) -> dict[str, Any]:
    """页数、扫描页、复制限制；打不开时给原因代码。"""
    if path is None:
        return {"problem": "NO_FILE"}
    try:
        info = await rul.inspect_pdf(path)
    except AppError as e:
        return {"problem": e.code.removeprefix("RUL_PDF_")}
    return {
        "pages": info.pages,
        "scanned": len(info.scanned),
        "copy_limited": info.copy_limited,
        "problem": None,
    }


async def propose_rule_kb(ctx: Ctx, a: RuleKbArgs) -> Result:
    assert ctx.session_id is not None
    async with UnitOfWork() as s:
        (titles,) = await gam.match_titles(s, [[a.name]])
        if not titles:
            return Result(None, {"note": NO_TITLE}, error="NOT_FOUND")
        exts = await gam.expansion_editions(s, [t.id for t in titles])
        # 扩展单独保存过的规则资料也列出来，由卡片标明属于哪个扩展（S29）
        ids = {t.id for t in titles} | {e.title_id for rows in exts.values() for e in rows}
        saved = [x for x in await rul.saved_files(s) if x.title_id in ids]
        uploads = [r for r in await files.list_files(s, ctx.session_id) if r.mime == PDF_MIME]
        conf = await rul.get_rul_settings(s)
    docs: list[dict[str, Any]] = [
        {
            "source_id": x.id,
            "title_id": x.title_id,
            "kind": x.kind,
            "name": x.name,
            "language": x.language,
            **await _look(x.path),
        }
        for x in saved
    ]
    docs += [
        {
            "file_id": r.id,
            "kind": "RULEBOOK",
            "name": r.name.removesuffix(".pdf")[:120],
            **await _look(files.path_of(r)),
        }
        for r in uploads
    ]
    if not docs:
        note = "没有可用的规则书：请店长上传 PDF，或先用找规则保存一份"
        return Result(None, {"note": note}, error="NO_SOURCE")
    display = {
        "game": a.name,
        "titles": [
            {
                "id": t.id,
                "name": t.name,
                "code": t.code,
                "editions": [
                    {"id": e.id, "name": e.name, "language": e.language} for e in t.editions
                ],
                "expansions": [asdict(e) for e in exts.get(t.id, [])],
            }
            for t in titles
        ],
        "pick": 0 if len(titles) == 1 and titles[0].exact else None,
        "docs": docs,
        "max_micro": conf.build_max_micro,
        "pictures": [conf.picture_min_percent, conf.picture_max_percent],
    }
    res = await _propose(ctx, "RULE_KB", {"docs": len(docs)}, display)
    if res.error:
        return res
    return Result(
        res.card,
        {
            "status": "已出卡片，等店长选好版本和资料、核对授权后点确认，才开始建库",
            "docs": [
                {
                    k: x.get(k)
                    for k in ("name", "kind", "pages", "scanned", "copy_limited", "problem")
                }
                for x in docs
            ],
            "note": "建库在后台跑，完成后是草稿；店长核对、复核测试后才能发布",
        },
    )


def _params(build: uuid.UUID, title: str, actor: Principal) -> dict[str, Any]:
    return {
        "build_id": str(build),
        "title": title[:60],
        "role": actor.role_code,
        "staff_id": str(actor.staff_id),
    }


async def _save_upload(
    session: AsyncSession, title_id: uuid.UUID, doc: RuleBuildDoc, principal: Principal
) -> uuid.UUID:
    assert doc.file_id is not None and doc.upload is not None
    row = await files.mine(session, doc.file_id, principal)
    if row.mime != PDF_MIME:
        raise AppError("RUL_PDF_BROKEN", "只能用 PDF 建库", status_code=422)
    data = rul.RuleUploadIn(title_id=title_id, **doc.upload.model_dump())
    return await rul.add_source_file(session, data, files.path_of(row), actor=principal)


async def book_choice(
    session: AsyncSession, jid: uuid.UUID, principal: Principal
) -> rul.BookChoice:
    return await rul.book_choice(session, await jobs.build_of(session, jid, principal))


async def pick_book(
    session: AsyncSession, jid: uuid.UUID, book: str, principal: Principal
) -> WbJobOut:
    """选定规则书并接着建库；提交后由调用方 kick。"""
    build = await jobs.build_of(session, jid, principal)
    await rul.pick_book(session, build, book, actor=principal)
    return await jobs.retry(session, jid, principal)


async def start_build(session: AsyncSession, body: RuleBuildIn, principal: Principal) -> WbJobOut:
    """登记上传的文件、检查资料、建后台任务，都在一个事务里；提交后由调用方 kick。"""
    assert principal.staff_id is not None
    ids: list[uuid.UUID] = []
    exts: dict[uuid.UUID, rul.BuildExpansion] = {}
    for doc in body.docs:
        ids.append(doc.source_id or await _save_upload(session, body.title_id, doc, principal))
        if doc.expansion is not None:
            exts[ids[-1]] = doc.expansion
    build = await rul.start_build(
        session,
        edition_id=body.edition_id,
        title_id=body.title_id,
        source_ids=ids,
        expansions=exts,
        copy_ok=body.copy_ok,
        actor=principal,
    )
    name = (await gam.title_names(session, [body.title_id])).get(body.title_id, "")
    job = await jobs.create(
        session,
        owner=principal.staff_id,
        kind="RULE_KB",
        params=_params(build, name, principal),
        session_id=body.session_id,
    )
    return jobs.out(job)


async def start_test(session: AsyncSession, kb_id: uuid.UUID, principal: Principal) -> WbJobOut:
    assert principal.staff_id is not None
    build = await rul.start_test(session, kb_id, actor=principal)
    name = await rul.kb_name(session, kb_id)
    job = await jobs.create(
        session,
        owner=principal.staff_id,
        kind="RULE_TEST",
        params=_params(build, name, principal),
        session_id=None,
    )
    return jobs.out(job)


async def start_lesson(
    session: AsyncSession, kb_id: uuid.UUID, principal: Principal, *, quiz: bool = False
) -> WbJobOut:
    assert principal.staff_id is not None
    build = await rul.start_lesson(session, kb_id, quiz=quiz, actor=principal)
    name = await rul.kb_name(session, kb_id)
    job = await jobs.create(
        session,
        owner=principal.staff_id,
        kind="RULE_QUIZ" if quiz else "RULE_LESSON",
        params=_params(build, name, principal),
        session_id=None,
    )
    return jobs.out(job)
