"""规则库维护（S24c spec §5、§6，RUL-06）：核对草稿、复核测试、发布、处理反馈。

草稿每次改动 revision 加 1，原来的测试结果随之作废。审计只写编号和状态，不写规则原文。
"""

import asyncio
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit
from app.plt.service.llm_price import get_price
from app.rul.adapters import ocr as ocrs
from app.rul.adapters import pdf
from app.rul.models import (
    DRAFT,
    HOUSE,
    PITFALL,
    PUBLISHED,
    WHOLE,
    QaMessage,
    RuleChunk,
    RuleFigure,
    RuleKb,
    RuleLessonStep,
    RuleLessonTest,
    RulePatch,
    RuleQuestion,
    RuleSection,
    RuleSource,
    RuleSynonym,
    RuleTest,
)
from app.rul.schemas import (
    FeedbackHandled,
    FeedbackRow,
    FigureEdit,
    KbAnswerOut,
    KbDetail,
    KbFigureOut,
    KbIncludeOut,
    KbLessonOut,
    KbPatchOut,
    KbRow,
    KbSectionOut,
    KbSourceOut,
    KbTestOut,
    LessonWhen,
    OriginsEdit,
    PatchEdit,
    QuestionFile,
    QuestionsEdit,
    RoleFile,
    RuleDetail,
    SectionEdit,
    SynonymFile,
    SynonymsEdit,
    TestIn,
    TestReview,
)
from app.rul.service import kb as kbs
from app.rul.service import lesson as lessons
from app.rul.service import sources
from app.rul.service.ask import engine_name
from app.rul.service.budget import BudgetExceeded, ledger
from app.rul.service.retrieval import split_chunks
from app.str import service as str_service

TESTS_MIN = 30
FEEDBACK_LIMIT = 100


class Bad(AppError):
    status_code = 422


# ---------- 查看 ----------


def _tested(kb: RuleKb) -> bool:
    r = kb.eval_result or {}
    return kb.tested_revision == kb.revision and r.get("engine") == engine_name(kb.format)


def _row(kb: RuleKb) -> dict[str, Any]:
    tested = _tested(kb)
    keep = ("id", "title_id", "edition_id", "name", "language", "rulebook_version", "version_no")
    return {
        k: getattr(kb, k) for k in (*keep, "status", "format", "created_at", "published_at")
    } | {
        "tested": tested,
        "passed": tested and bool((kb.eval_result or {}).get("passed")),
    }


_SEGMENT = re.compile(r"^([A-Z]+)\d+-(\d+)$")


async def _get(session: AsyncSession, kb_id: uuid.UUID) -> RuleKb:
    kb = await session.get(RuleKb, kb_id)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    return kb


async def name_of(session: AsyncSession, kb_id: uuid.UUID) -> str:
    return (await _get(session, kb_id)).name


async def row(session: AsyncSession, kb_id: uuid.UUID) -> KbRow:
    return KbRow(**_row(await _get(session, kb_id)))


async def list_kbs(session: AsyncSession) -> list[KbRow]:
    rows = await session.scalars(
        select(RuleKb)
        .where(RuleKb.store_id == current_store_id())
        .order_by(RuleKb.name, RuleKb.edition_id, RuleKb.version_no.desc())
    )
    kbs = list(rows)
    steps = await lessons.steps_by_kb(session, [k.id for k in kbs])
    return [
        KbRow(
            **_row(k),
            lesson_waiting=sum(x.confirmed_at is None for x in steps.get(k.id, [])),
        )
        for k in kbs
    ]


def _must_review(t: RuleTest) -> bool:
    return t.model_grade is not None and (t.kind == PITFALL or t.model_grade != "RIGHT")


def _blockers(
    kb: RuleKb, tests: list[RuleTest], figures: list[RuleFigure], unmarked: bool
) -> list[str]:
    # 图表先处理：补录会让测试作废
    out = ["FIGURES"] if any(x.status is None for x in figures) else []
    out += ["ORIGIN"] if unmarked else []  # 有段落没标来历（S31）
    if not _tested(kb):
        return [*out, "NOT_TESTED"]
    if any(t.model_grade in (None, "BROKEN") for t in tests):
        return [*out, "BROKEN"]
    if any(_must_review(t) and t.reviewed_at is None for t in tests):
        out.append("REVIEW")
    if not (kb.eval_result or {}).get("passed"):
        out.append("NOT_PASSED")
    return out


async def _figures(session: AsyncSession, kb_id: uuid.UUID) -> list[RuleFigure]:
    return list(
        await session.scalars(
            select(RuleFigure).where(RuleFigure.kb_id == kb_id).order_by(RuleFigure.position)
        )
    )


def _in_order(kb: RuleKb, rows: Iterable[RuleSection]) -> list[RuleSection]:
    """按规则书的顺序排：编号不能当文字比（R10-1 会排在 R2-1 前面），补录的图表插回所在页。"""
    if kb.format != WHOLE:
        return sorted(rows, key=lambda x: x.code)
    docs = {s["doc"]: i for i, s in enumerate(kb.sources)}

    def key(x: RuleSection) -> tuple[int, int, int]:
        m = _SEGMENT.match(x.code)
        return docs.get(x.doc, len(docs)), x.page, int(m[2]) if m else 0

    return sorted(rows, key=key)


async def detail(session: AsyncSession, kb_id: uuid.UUID) -> KbDetail:
    kb = await _get(session, kb_id)
    sections = list(
        await session.scalars(
            select(RuleSection).where(RuleSection.kb_id == kb.id).order_by(RuleSection.id)
        )
    )
    patches = await session.scalars(
        select(RulePatch).where(RulePatch.kb_id == kb.id).order_by(RulePatch.code)
    )
    synonyms = await session.scalars(
        select(RuleSynonym).where(RuleSynonym.kb_id == kb.id).order_by(RuleSynonym.id)
    )
    questions = await session.scalars(
        select(RuleQuestion).where(RuleQuestion.kb_id == kb.id).order_by(RuleQuestion.position)
    )
    tests = await kbs.tests_of(session, kb.id)
    steps = await lessons.steps_of(session, kb.id)
    figures = await _figures(session, kb.id)
    return KbDetail(
        **_row(kb),
        includes=[KbIncludeOut(**x) for x in kb.includes],
        sources=[KbSourceOut(**s) for s in kb.sources],
        sections=[
            KbSectionOut.model_validate(s, from_attributes=True) for s in _in_order(kb, sections)
        ],
        patches=[
            KbPatchOut(
                code=p.code,
                kind=p.kind,  # type: ignore[arg-type]
                text=p.text,
                basis=p.basis,
                source_level=p.source_level,
                status=p.status,  # type: ignore[arg-type]
                sections=p.sections,
                supersedes=[o["text"] for o in p.supersedes],
            )
            for p in patches
        ],
        synonyms=[SynonymFile(aliases=x.aliases, term=x.term) for x in synonyms],
        questions=[
            QuestionFile(text=q.text, kind=q.kind, refs=q.refs)  # type: ignore[arg-type]
            for q in questions
        ],
        tests=[
            KbTestOut(
                id=t.id,
                position=t.position,
                kind=t.kind,  # type: ignore[arg-type]
                question=t.question,
                expect=t.expect,
                refs=t.refs,
                answers=[KbAnswerOut(**a) for a in t.answers],
                model_grade=t.model_grade,
                model_note=t.model_note,
                staff_grade=t.staff_grade,
                must_review=_must_review(t),
                reviewed=t.reviewed_at is not None,
            )
            for t in tests
        ],
        counts=(kb.eval_result or {}).get("counts", {}),
        to_review=sum(_must_review(t) and t.reviewed_at is None for t in tests),
        blockers=_blockers(kb, tests, figures, any(s.origin is None for s in sections))
        if kb.status == DRAFT
        else [],
        figures=[KbFigureOut.model_validate(x, from_attributes=True) for x in figures],
        roles=[RoleFile(**r) for r in kb.roles],
        lesson=[
            KbLessonOut(
                id=x.id,
                kind=x.kind,  # type: ignore[arg-type]
                stage=x.stage,  # type: ignore[arg-type]
                title=x.title,
                trigger=x.trigger,
                when=LessonWhen(**x.when),
                text=x.text,
                example=x.example,
                refs=x.refs,
                note=x.note,
                confirmed=x.confirmed_at is not None,
            )
            for x in steps
        ],
        lesson_ready=lessons.ready(kb, steps),
    )


# ---------- 改草稿 ----------


async def _touch(
    session: AsyncSession, kb: RuleKb, actor: Principal, action: str, **what: Any
) -> None:
    """内容变了：测试作废，写审计。"""
    kb.revision += 1
    await audit.record(
        session,
        actor=actor,
        action=f"rul.kb.{action}",
        target_type="rule_kb",
        target_id=str(kb.id),
        after={"revision": kb.revision, **what},
    )
    await session.flush()


async def _rechunk(
    session: AsyncSession, kb: RuleKb, code: str, title: str, text: str | None
) -> None:
    """重算一个小节或补丁卡的检索片段；text 为空表示删掉。没有向量的知识库只用关键词，不用算。"""
    await session.execute(
        delete(RuleChunk).where(RuleChunk.kb_id == kb.id, RuleChunk.ref_code == code)
    )
    if text is None or kb.embed_model is None:
        return
    pieces = split_chunks(title, text)
    embedder, vectors = await asyncio.to_thread(kbs._embed, pieces)
    if embedder is None or vectors is None or embedder.name != kb.embed_model:
        raise Conflict("RUL_KB_EMBED", "检索用的向量模型和建库时不同，不能修改，请重新建库")
    session.add_all(
        RuleChunk(id=new_id(), kb_id=kb.id, ref_code=code, text=piece, vec=vec.tolist())
        for piece, vec in zip(pieces, vectors, strict=True)
    )


async def _known(session: AsyncSession, kb: RuleKb) -> tuple[set[str], set[str]]:
    s = set(await session.scalars(select(RuleSection.code).where(RuleSection.kb_id == kb.id)))
    p = set(await session.scalars(select(RulePatch.code).where(RulePatch.kb_id == kb.id)))
    return s, p


def _check_refs(refs: list[str], known: set[str]) -> None:
    if missing := sorted(set(refs) - known):
        raise Bad("RUL_KB_REF", f"没有这些编号：{'、'.join(missing)}")


async def edit_section(
    session: AsyncSession, kb_id: uuid.UUID, code: str, data: SectionEdit, *, actor: Principal
) -> None:
    kb = await kbs.own_draft(session, kb_id)
    row = await session.scalar(
        select(RuleSection).where(RuleSection.kb_id == kb.id, RuleSection.code == code)
    )
    if row is None:
        raise NotFound("RUL_KB_REF", "没有这个小节")
    if not data.title and kb.format != WHOLE:
        raise Bad("RUL_KB_TITLE", "小节要有标题")
    if (row.title, row.text) == (data.title, data.text):
        return  # 没有改动，测试结果仍然有效
    for p in await session.scalars(select(RulePatch).where(RulePatch.kb_id == kb.id)):
        if any(o["section"] == code and o["text"] not in data.text for o in p.supersedes):
            raise Bad("RUL_KB_SUPERSEDED", f"补丁卡 {p.code} 取代了这一节里的一句，这句不能改")
    row.title, row.text, row.origin = data.title, data.text, "EDITED"  # 店长可以改正（S31）
    await _rechunk(session, kb, code, data.title, data.text)
    await lessons.stale(session, kb.id, code)
    # 合并版跟着更新
    for whole in await session.scalars(select(RuleSection).where(RuleSection.kb_id == kb.id)):
        if code in whole.covers:
            parts = {
                s.code: s.text
                for s in await session.scalars(
                    select(RuleSection).where(
                        RuleSection.kb_id == kb.id, RuleSection.code.in_(whole.covers)
                    )
                )
            }
            whole.text = "\n".join(parts[c] for c in whole.covers)
            whole.origin = "EDITED"
            await _rechunk(session, kb, whole.code, whole.title, whole.text)
            await lessons.stale(session, kb.id, whole.code)
    await _touch(session, kb, actor, "section", code=code)


async def put_origins(
    session: AsyncSession, kb_id: uuid.UUID, data: OriginsEdit, *, actor: Principal
) -> None:
    """标来历：只用于显示，不增加内容版本号，测试结果仍有效；已发布的也能标（S31）。"""
    kb = await lessons.own(session, kb_id)
    codes = set(data.codes)
    rows = list(
        await session.scalars(
            select(RuleSection).where(RuleSection.kb_id == kb.id, RuleSection.code.in_(codes))
        )
    )
    _check_refs(data.codes, {x.code for x in rows})
    for x in rows:
        x.origin = data.origin
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.origin",
        target_type="rule_kb",
        target_id=str(kb.id),
        after={"origin": data.origin, "count": len(rows)},
    )
    await session.flush()


async def _figure(session: AsyncSession, kb: RuleKb, figure_id: uuid.UUID) -> RuleFigure:
    row = await session.get(RuleFigure, figure_id)
    if row is None or row.kb_id != kb.id:
        raise NotFound("RUL_FIGURE_NOT_FOUND", "没有这处图表")
    return row


async def _figure_file(session: AsyncSession, row: RuleFigure) -> Path:
    src = await session.get(RuleSource, row.source_id)
    path = sources.path_of(src) if src else None
    if path is None:
        raise NotFound("RUL_SOURCE_NO_FILE", "这份资料没有保存文件")
    return path


async def figure_image(session: AsyncSession, kb_id: uuid.UUID, figure_id: uuid.UUID) -> bytes:
    row = await _figure(session, await _get(session, kb_id), figure_id)
    path = await _figure_file(session, row)
    try:
        return await asyncio.to_thread(pdf.picture, path, row.page, row.box)
    except pdf.PdfError as e:
        raise NotFound("RUL_SOURCE_NO_FILE", "这份资料没有保存文件") from e


async def read_figure(kb_id: uuid.UUID, figure_id: uuid.UUID, *, actor: Principal) -> None:
    """店长点"识别"：只把这一块发去识别，结果只当补录的草稿，不进规则库，测试仍有效（S29）。

    自己管理事务：识别期间不占数据库连接。已有草稿或处理过的不再识别，不重复付费。
    """
    async with UnitOfWork() as s:
        row = await _figure(s, await kbs.own_draft(s, kb_id), figure_id)
        if row.status is not None:
            raise Conflict("RUL_FIGURE_DONE", "这处图表已经处理过，不用再识别")
        if row.text or row.is_table:
            return
        path, spot, ref = await _figure_file(s, row), (row.page, row.box), new_id()
        try:
            blob = await asyncio.to_thread(pdf.images, path, [spot])
        except pdf.PdfError as e:
            raise NotFound("RUL_SOURCE_NO_FILE", "这份资料没有保存文件") from e
        price = (await get_price(s)).price_ocr
        try:
            await ledger().reserve(
                s, actor, ref_id=ref, amount=price, day=await str_service.business_day(s)
            )
        except BudgetExceeded as e:
            raise AppError("RUL_FIGURE_BUDGET", "今天的费用额度用完了", status_code=429) from e
    cost, text = price, None  # 没有明确结果（取消、超时）时按已计费算
    try:
        text = (await ocrs.ocr().read(blob, 1))[0].text
    except ocrs.OcrError as e:
        cost = price if e.billable else 0
        raise AppError(
            "RUL_FIGURE_OCR", "文字识别失败，可以重试，或对照截图补录", status_code=502
        ) from e
    finally:
        await asyncio.shield(_figure_read(kb_id, figure_id, ref, cost, text, actor))


async def _figure_read(
    kb_id: uuid.UUID,
    figure_id: uuid.UUID,
    ref: uuid.UUID,
    cost: int,
    text: str | None,
    actor: Principal,
) -> None:
    async with UnitOfWork() as s:
        await ledger().settle(s, ref_id=ref, actual=cost)
        row = await s.get(RuleFigure, figure_id, with_for_update=True)
        if row is None or text is None:
            return
        if row.status is None and not row.text:  # 识别期间店长可能已经处理了
            row.text = text
        await audit.record(
            s,
            actor=actor,
            action="rul.kb.figure_read",
            target_type="rule_kb",
            target_id=str(kb_id),
            after={"position": row.position, "cost_micro": cost},
        )


async def _new_section(
    session: AsyncSession, kb: RuleKb, figure: RuleFigure
) -> tuple[str, str | None]:
    """整本规则：接着同一页的编号往下排（R12-3 → R12-4），扩展跟着同一份资料。"""
    rows = (
        await session.execute(
            select(RuleSection.code, RuleSection.ext, RuleSection.page).where(
                RuleSection.kb_id == kb.id, RuleSection.doc == figure.doc
            )
        )
    ).all()
    found = [(m, ext, page) for code, ext, page in rows if (m := _SEGMENT.match(code))]
    if not found:
        return "", None
    last = max((int(m[2]) for m, _, page in found if page == figure.page), default=0)
    exts = {ext for _, ext, _ in found}
    return f"{found[0][0][1]}{figure.page}-{last + 1}", exts.pop() if len(exts) == 1 else None


async def handle_figure(
    session: AsyncSession,
    kb_id: uuid.UUID,
    figure_id: uuid.UUID,
    data: FigureEdit,
    *,
    actor: Principal,
) -> None:
    """补录成新小节（测试作废），或标为不用补录（内容没变，测试仍有效）。"""
    kb = await kbs.own_draft(session, kb_id)
    row = await _figure(session, kb, figure_id)
    if row.status == "ADDED":
        raise Conflict("RUL_FIGURE_HANDLED", "这处图表已经补录过，请到小节里修改")
    if data.title is None or data.text is None:
        row.status = "DONE"
        await audit.record(
            session,
            actor=actor,
            action="rul.kb.figure",
            target_type="rule_kb",
            target_id=str(kb.id),
            after={"position": row.position, "status": row.status},
        )
        await session.flush()
        return
    known, _ = await _known(session, kb)
    code, ext = await _new_section(session, kb, row) if kb.format == WHOLE else ("", None)
    n = 1
    while not code or code in known:
        code = f"S{n:03d}"
        n += 1
    session.add(
        RuleSection(
            id=new_id(),
            kb_id=kb.id,
            code=code,
            doc=row.doc,
            page=row.page,
            title=data.title,
            text=data.text,
            covers=[],
            ext=ext,
            origin="TRANSCRIBED",
        )
    )
    row.status = "ADDED"
    await _rechunk(session, kb, code, data.title, data.text)
    await _touch(session, kb, actor, "figure", position=row.position, status=row.status, code=code)


async def _patch(session: AsyncSession, kb: RuleKb, code: str) -> RulePatch:
    row = await session.scalar(
        select(RulePatch).where(RulePatch.kb_id == kb.id, RulePatch.code == code)
    )
    if row is None:
        raise NotFound("RUL_KB_REF", "没有这张补丁卡")
    return row


async def save_patch(
    session: AsyncSession, kb_id: uuid.UUID, code: str | None, data: PatchEdit, *, actor: Principal
) -> None:
    """改一张补丁卡或新增（code 为空）；保存即店员确认。"""
    kb = await kbs.own_draft(session, kb_id)
    if data.kind == HOUSE and kb.format != WHOLE:
        # 旧流程把补丁卡都当官方说明，分不出是本店的约定
        raise Conflict("RUL_KB_HOUSE", "这份规则库还是旧格式，不能写本店的约定，请重新建库")
    sections, patches = await _known(session, kb)
    _check_refs(data.sections, sections)
    status = "UNCLEAR" if data.kind == "UNCLEAR" else "STAFF"
    new = code is None
    if code is None:
        n = 1
        while f"P{n:03d}" in patches:
            n += 1
        code = f"P{n:03d}"
    if new:
        session.add(
            RulePatch(
                id=new_id(),
                kb_id=kb.id,
                code=code,
                source_level="A",
                status=status,
                supersedes=[],
                **data.model_dump(),
            )
        )
    else:
        row = await _patch(session, kb, code)
        for k, v in data.model_dump().items():
            setattr(row, k, v)
        row.status = status
        await lessons.stale(session, kb.id, code)
    await _rechunk(session, kb, code, "", data.text)
    await _touch(session, kb, actor, "patch", code=code, status=status)


async def drop_patch(
    session: AsyncSession, kb_id: uuid.UUID, code: str, *, actor: Principal
) -> None:
    kb = await kbs.own_draft(session, kb_id)
    row = await _patch(session, kb, code)
    # 指着它的常问问题、测试题去掉这个编号；没有别的依据的常问问题一起删
    for q in await session.scalars(select(RuleQuestion).where(RuleQuestion.kb_id == kb.id)):
        if code in q.refs:
            if left := [c for c in q.refs if c != code]:
                q.refs = left
            else:
                await session.delete(q)
    for t in await kbs.tests_of(session, kb.id):
        if code in t.refs:
            t.refs = [c for c in t.refs if c != code] or list(row.sections)
    await lessons.stale(session, kb.id, code, instead=list(row.sections)[:5])
    await session.delete(row)
    await _rechunk(session, kb, code, "", None)
    await _touch(session, kb, actor, "patch_delete", code=code)


async def put_synonyms(
    session: AsyncSession, kb_id: uuid.UUID, data: SynonymsEdit, *, actor: Principal
) -> None:
    kb = await kbs.own_draft(session, kb_id)
    await session.execute(delete(RuleSynonym).where(RuleSynonym.kb_id == kb.id))
    session.add_all(RuleSynonym(id=new_id(), kb_id=kb.id, **x.model_dump()) for x in data.synonyms)
    await _touch(session, kb, actor, "synonyms", count=len(data.synonyms))


async def put_questions(
    session: AsyncSession, kb_id: uuid.UUID, data: QuestionsEdit, *, actor: Principal
) -> None:
    kb = await kbs.own_draft(session, kb_id)
    sections, patches = await _known(session, kb)
    _check_refs([c for q in data.questions for c in q.refs], sections | patches)
    await session.execute(delete(RuleQuestion).where(RuleQuestion.kb_id == kb.id))
    await session.flush()
    session.add_all(
        RuleQuestion(id=new_id(), kb_id=kb.id, position=i, **q.model_dump())
        for i, q in enumerate(data.questions)
    )
    await _touch(session, kb, actor, "questions", count=len(data.questions))


# ---------- 测试题 ----------


async def _add_test(session: AsyncSession, kb: RuleKb, data: TestIn, actor: Principal) -> None:
    sections, patches = await _known(session, kb)
    _check_refs(data.refs, sections | patches)
    last = await session.scalar(select(func.max(RuleTest.position)).where(RuleTest.kb_id == kb.id))
    session.add(RuleTest(id=new_id(), kb_id=kb.id, position=(last or 0) + 1, **data.model_dump()))
    await _touch(session, kb, actor, "test_add", position=(last or 0) + 1)


async def add_test(
    session: AsyncSession, kb_id: uuid.UUID, data: TestIn, *, actor: Principal
) -> None:
    await _add_test(session, await kbs.own_draft(session, kb_id), data, actor)


async def _test(session: AsyncSession, kb: RuleKb, test_id: uuid.UUID) -> RuleTest:
    t = await session.get(RuleTest, test_id)
    if t is None or t.kb_id != kb.id:
        raise NotFound("RUL_TEST_NOT_FOUND", "没有这道测试题")
    return t


async def drop_test(
    session: AsyncSession, kb_id: uuid.UUID, test_id: uuid.UUID, *, actor: Principal
) -> None:
    """删题也要重新测试：不能靠删掉答错的题来达标而不留痕迹。"""
    kb = await kbs.own_draft(session, kb_id)
    t = await _test(session, kb, test_id)
    left = [x for x in await kbs.tests_of(session, kb.id) if x.id != t.id]
    if len(left) < TESTS_MIN or not any(x.kind == t.kind for x in left):
        raise Conflict("RUL_TEST_MIN", f"至少要留 {TESTS_MIN} 道题，并且每一类都要有")
    await session.delete(t)
    await _touch(
        session, kb, actor, "test_delete", position=t.position, kind=t.kind, grade=t.model_grade
    )


async def review(
    session: AsyncSession,
    kb_id: uuid.UUID,
    test_id: uuid.UUID,
    data: TestReview,
    *,
    actor: Principal,
) -> None:
    kb = await kbs.own_draft(session, kb_id)
    if not _tested(kb):
        raise Conflict("RUL_KB_NOT_TESTED", "内容、模型或提示词变过，要先重新测试")
    t = await _test(session, kb, test_id)
    if t.model_grade in (None, "BROKEN"):
        raise Conflict("RUL_TEST_BROKEN", "这道题没有测出结果，要重新测试")
    before = t.staff_grade
    t.staff_grade, t.reviewed_at = data.grade, clock.now()
    await session.flush()
    result = await kbs.refresh_eval(session, kb, engine_name(kb.format))
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.review",
        target_type="rule_kb",
        target_id=str(kb.id),
        before={"position": t.position, "model": t.model_grade, "staff": before},
        after={"staff": data.grade, "passed": result.passed},
    )


# ---------- 发布、复制、删除 ----------


async def publish(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> None:
    kb = await kbs.own_draft(session, kb_id)
    unmarked = await session.scalar(
        select(func.count()).where(RuleSection.kb_id == kb.id, RuleSection.origin.is_(None))
    )
    tests, figures = await kbs.tests_of(session, kb.id), await _figures(session, kb.id)
    why = _blockers(kb, tests, figures, bool(unmarked))
    if "FIGURES" in why:
        raise Conflict("RUL_KB_FIGURES", "还有没读到的图表没有处理")
    if "ORIGIN" in why:
        raise Conflict("RUL_KB_ORIGIN", "还有段落没有标明来历")
    if "REVIEW" in why:
        raise Conflict("RUL_KB_REVIEW", "还有必须复核的测试题没有看")
    if why:
        raise Conflict("RUL_KB_NOT_TESTED", "没有用当前内容、模型和提示词通过发布前测试")
    await kbs.publish(session, kb.id, actor=actor)


async def copy(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> uuid.UUID:
    """把一份知识库连同测试题复制成新草稿（测试结果不带过去）。"""
    old = await _get(session, kb_id)
    await kbs._lock_edition(session, old.edition_id)
    last = await session.scalar(
        select(func.max(RuleKb.version_no)).where(
            RuleKb.store_id == old.store_id, RuleKb.edition_id == old.edition_id
        )
    )
    keep = (
        "store_id",
        "edition_id",
        "title_id",
        "name",
        "language",
        "rulebook_version",
        "format",
        "includes",
        "roles",
    )
    kb = RuleKb(
        id=new_id(),
        version_no=(last or 0) + 1,
        status=DRAFT,
        sources=old.sources,
        embed_model=old.embed_model,
        created_at=clock.now(),
        **{k: getattr(old, k) for k in keep},
    )
    session.add(kb)
    await session.flush()
    reset = {"answers", "model_grade", "model_note", "staff_grade", "reviewed_at"}
    reset |= {"answer", "grade"}  # 学完测试（S31）
    for model in (
        RuleSection,
        RulePatch,
        RuleSynonym,
        RuleQuestion,
        RuleChunk,
        RuleTest,
        RuleLessonStep,
        RuleLessonTest,
        RuleFigure,
    ):
        skip = {"id", "kb_id", *reset, *(("note",) if model is RuleLessonTest else ())}
        cols = [c.key for c in model.__table__.columns if c.key not in skip]
        rows = await session.scalars(select(model).where(model.kb_id == old.id).order_by(model.id))
        session.add_all(
            [model(id=new_id(), kb_id=kb.id, **{c: getattr(r, c) for c in cols}) for r in rows]
        )
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.copy",
        target_type="rule_kb",
        target_id=str(kb.id),
        after={"from": str(old.id), "version_no": kb.version_no},
    )
    await session.flush()
    return kb.id


async def drop(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> None:
    kb = await kbs.own_draft(session, kb_id)
    for model in (RuleSection, RulePatch, RuleSynonym, RuleQuestion, RuleChunk):
        await session.execute(delete(model).where(model.kb_id == kb.id))
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.delete",
        target_type="rule_kb",
        target_id=str(kb.id),
        before={"edition_id": str(kb.edition_id), "version_no": kb.version_no},
    )
    await session.delete(kb)


# ---------- "答得不对"的反馈 ----------


async def _target(session: AsyncSession, asked: RuleKb) -> RuleKb:
    """反馈要加进哪一份：同一版本最新的草稿，没有就用线上版（会先复制成草稿）。"""
    rows = list(
        await session.scalars(
            select(RuleKb)
            .where(
                RuleKb.store_id == asked.store_id,
                RuleKb.edition_id == asked.edition_id,
                RuleKb.status.in_((DRAFT, PUBLISHED)),
            )
            .order_by(RuleKb.version_no.desc())
        )
    )
    return next((k for k in rows if k.status == DRAFT), rows[0] if rows else asked)


async def feedback(session: AsyncSession) -> list[FeedbackRow]:
    rows = await session.execute(
        select(QaMessage, RuleKb)
        .join(RuleKb, RuleKb.id == QaMessage.kb_id)
        .where(
            QaMessage.store_id == current_store_id(),
            QaMessage.helpful.is_(False),
            QaMessage.handled.is_(None),
        )
        .order_by(QaMessage.created_at.desc())
        .limit(FEEDBACK_LIMIT)
    )
    found = list(rows)
    targets = {kb.id: (await _target(session, kb)).id for _, kb in found}
    return [
        FeedbackRow(
            id=m.id,
            kb_id=targets[kb.id],
            title_id=kb.title_id,
            game=kb.name,
            version_no=kb.version_no,
            question=m.question,
            result=m.result,
            conclusion=m.conclusion or "",
            answer=m.answer or "",
            details=[RuleDetail(**x) for x in m.details],
            cites=list(dict.fromkeys(c["label"] for c in m.cites)),
            reason=m.feedback_reason,  # type: ignore[arg-type]
            created_at=m.created_at,
        )
        for m, kb in found
    ]


async def handle(
    session: AsyncSession, message_id: uuid.UUID, test: TestIn | None, *, actor: Principal
) -> FeedbackHandled:
    msg = await session.get(QaMessage, message_id, with_for_update=True)
    if msg is None or msg.store_id != current_store_id() or msg.helpful is not False:
        raise NotFound("RUL_MESSAGE_NOT_FOUND", "没有这条反馈")
    if msg.handled is not None:
        raise Conflict("RUL_FEEDBACK_HANDLED", "这条反馈已经处理过")
    draft_id = None
    if test is not None:
        asked = await _get(session, msg.kb_id)
        await kbs._lock_edition(session, asked.edition_id)
        target = await _target(session, asked)
        if target.status == DRAFT:
            draft_id = target.id
        else:
            draft_id = await copy(session, target.id, actor=actor)
        await _add_test(session, await kbs.own_draft(session, draft_id), test, actor)
    msg.handled = "TEST" if test else "DISMISSED"
    msg.handled_at = clock.now()
    await audit.record(
        session,
        actor=actor,
        action="rul.feedback.handle",
        target_type="qa_message",
        target_id=str(msg.id),
        after={"handled": msg.handled, "kb_id": str(draft_id) if draft_id else None},
    )
    return FeedbackHandled(kb_id=draft_id)
