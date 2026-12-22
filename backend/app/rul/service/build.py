"""从规则书自动建库、重新测试（S24c spec §4）。由 AGT 的后台任务调用，自己管理事务。

- 每次模型调用先在账本预留、写一行 rule_build_call，拿到回复后结算并存下。重试时流程从头走一遍，
  做过的调用直接取存下的回复，不重复付费。
- 模型调用期间不占数据库连接。
- 建库只产出草稿；发布由店长在 library.py 里做。
"""

import asyncio
import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.plt.service.llm_price import LlmPrice, get_price, max_tokens_in
from app.rul.adapters import llm as llms
from app.rul.adapters import ocr as ocrs
from app.rul.adapters import pdf
from app.rul.models import (
    ANSWERED,
    UNSURE,
    RuleBuild,
    RuleBuildCall,
    RuleFigure,
    RuleKb,
    RulePage,
    RulePatch,
    RuleSection,
    RuleSource,
    RuleTest,
)
from app.rul.schemas import KbFile, LessonFile, RulSettings
from app.rul.service import drafting as d
from app.rul.service import kb as kbs
from app.rul.service import lesson as lessons
from app.rul.service import sources
from app.rul.service.answer import Checked
from app.rul.service.ask import answer_once, engine_name
from app.rul.service.budget import BudgetExceeded, ledger
from app.rul.service.retrieval import KbIndex, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import squash
from app.str import service as str_service

log = logging.getLogger(__name__)

PARALLEL = 4
RUNS = 3  # 每题问几次，取最差（S24a plan §8）
TRIES = 3
DRAFT_TOKENS, DRAFT_SECONDS = 6000, 180
WANTED = {"PITFALL": 12, "NORMAL": 22, "NONE": 10}
AT_LEAST = {"PITFALL": 10, "NORMAL": 18, "NONE": 8}
VERIFY_EACH, JUDGE_EACH = 6, 5
SPARE = 4  # "没写到"的题多出几道，核对时会去掉其实写了的
STARTERS = 6  # 常问问题：易错点、普通各取几条
ORDER = ("RULEBOOK", "GLOSSARY", "ERRATA", "FAQ", "REPLY")
BOOKS = ("RULEBOOK", "GLOSSARY")
WORSE = {"RIGHT": 0, "MISS": 1, "WRONG": 2, "BROKEN": 3}

Progress = Callable[[int, str], Awaitable[None]]


class BuildStop(Exception):
    """不能继续。code 给界面翻译：

    BUDGET、MODEL、OCR、NO_TEXT、SOURCE_GONE、FEW_TESTS、NO_LESSON、KB_GONE、PDF_*。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------- 计费和断点 ----------


async def _finish[T](work: Awaitable[T]) -> T:
    """记账要么没开始、要么做完：等的时候被取消，也做完再停。"""
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait([task])
        raise


class _Meter:
    """记账、存回复、限制总费用。也当作 RulesLlm 用，这样答题走的是和线上一样的流程。"""

    def __init__(self, build_id: uuid.UUID, actor: Principal, price: LlmPrice, cap: int) -> None:
        self.build_id, self.actor, self.price, self.cap = build_id, actor, price, cap
        self.name = llms.rules_llm().name
        self.salt = ""
        self._slots = asyncio.Semaphore(PARALLEL)

    def tagged(self, salt: str) -> _Meter:
        """同样的问题要重复问时，用不同的标记区分。"""
        other = _Meter(self.build_id, self.actor, self.price, self.cap)
        other.salt, other._slots = salt, self._slots
        return other

    async def _begin(self, key: str, amount: int) -> str | uuid.UUID:
        """有存下的回复就返回它，否则预留费用，返回账本编号。"""
        async with UnitOfWork() as s:
            build = await s.get(RuleBuild, self.build_id, with_for_update=True)
            if build is None:
                raise BuildStop("KB_GONE")
            row = await s.get(RuleBuildCall, (self.build_id, key))
            if row is not None and row.reply is not None:
                return row.reply
            if row is not None:  # 上次没等到结果就中断了，可能已计费
                await ledger().settle(s, ref_id=row.ref_id, actual=row.reserved_micro)
                build.cost_micro += row.reserved_micro
                await s.delete(row)
                await s.flush()
            held = await s.scalar(
                select(func.coalesce(func.sum(RuleBuildCall.reserved_micro), 0)).where(
                    RuleBuildCall.build_id == self.build_id, RuleBuildCall.reply.is_(None)
                )
            )
            over = build.cost_micro + int(held or 0) + amount > self.cap
            if not over:
                ref = new_id()
                try:
                    await ledger().reserve(
                        s,
                        self.actor,
                        ref_id=ref,
                        amount=amount,
                        day=await str_service.business_day(s),
                    )
                except BudgetExceeded as e:
                    raise BuildStop("BUDGET") from e
                s.add(
                    RuleBuildCall(
                        build_id=self.build_id,
                        key=key,
                        ref_id=ref,
                        reserved_micro=amount,
                        created_at=clock.now(),
                    )
                )
        if over:  # 上面中断调用的结算要保留，所以出了事务再停
            raise BuildStop("BUDGET")
        return ref

    async def _hold(self, key: str, amount: int) -> str | uuid.UUID:
        """预留到一半被取消时，等它做完再退回，不留下没有结清的费用。"""
        work = asyncio.ensure_future(self._begin(key, amount))
        try:
            return await _finish(work)
        except asyncio.CancelledError:
            if work.exception() is None and isinstance(got := work.result(), uuid.UUID):
                await self._end(key, got, 0, None)
            raise

    async def _end(self, key: str, ref: uuid.UUID, actual: int, reply: str | None) -> None:
        async with UnitOfWork() as s:
            build = await s.get(RuleBuild, self.build_id, with_for_update=True)
            await ledger().settle(s, ref_id=ref, actual=actual)
            if build is None:
                return
            build.cost_micro += actual
            where = (RuleBuildCall.build_id == self.build_id, RuleBuildCall.key == key)
            if reply is None:
                await s.execute(delete(RuleBuildCall).where(*where))
            else:
                await s.execute(update(RuleBuildCall).where(*where).values(reply=reply))

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = llms.MAX_OUTPUT_TOKENS,
        timeout: float = llms.TIMEOUT_SECONDS,
        effort: llms.Effort | None = None,
    ) -> llms.LlmReply:
        # 同一问题的两次回答只有思考强度不同，不能当成同一次调用
        parts = (self.name, self.salt, system, user, *([effort] if effort else ()))
        key = hashlib.sha256("\0".join(parts).encode()).hexdigest()
        worst = self.price.cost_micro(max_tokens_in(system, user), 0, max_tokens)
        async with self._slots:
            for left in reversed(range(TRIES)):
                got = await self._hold(key, worst)
                if isinstance(got, str):
                    return llms.LlmReply(got, 0, 0, 0)
                # 没有明确结果（取消、超时）时按最大值结算
                cost, text = worst, None
                try:
                    r = await llms.rules_llm().complete(
                        system, user, max_tokens=max_tokens, timeout=timeout, effort=effort
                    )
                    cost = self.price.cost_micro(r.tokens_in, r.tokens_cached, r.tokens_out)
                    text = r.text
                    return r
                except llms.LlmError as e:
                    if not e.billable:
                        cost = 0
                    if not left:
                        raise
                finally:
                    await _finish(self._end(key, got, cost, text))
                await asyncio.sleep(2 if self.name != "mock" else 0)
        raise AssertionError("unreachable")

    async def draft(self, system: str, user: str, key: str) -> dict[str, Any]:
        """要一段 JSON，key 是必须有的数组。结构不对就换个标记再要。"""
        for n in range(TRIES):
            model = self.tagged(f"{self.salt}/{n}") if n else self
            try:
                r = await model.complete(
                    system, user, max_tokens=DRAFT_TOKENS, timeout=DRAFT_SECONDS
                )
                return d.parse(r.text, key)
            except llms.LlmError as e:
                raise BuildStop("MODEL") from e
            except d.BadReply:
                continue
        raise BuildStop("MODEL")

    async def ocr(
        self, source: uuid.UUID, path: Path, spots: list[tuple[int, list[int] | None]]
    ) -> list[ocrs.OcrPage]:
        """识别整页（坐标为空）或页里的一块。"""
        key = hashlib.sha256(f"ocr\0{source}\0{spots}".encode()).hexdigest()
        amount = self.price.price_ocr * len(spots)
        blob = await asyncio.to_thread(pdf.images, path, spots)
        for left in reversed(range(TRIES)):
            got = await self._hold(key, amount)
            if isinstance(got, str):
                return [ocrs.OcrPage(**x) for x in json.loads(got)]
            cost, text = amount, None
            try:
                out = await ocrs.ocr().read(blob, len(spots))
                text = json.dumps([asdict(x) for x in out], ensure_ascii=False)
                return out
            except ocrs.OcrError as e:
                if not e.billable:
                    cost = 0
                if not left:
                    raise BuildStop("OCR") from e
            finally:
                await _finish(self._end(key, got, cost, text))
        raise AssertionError("unreachable")


# ---------- 开始 ----------


async def start(
    session: AsyncSession,
    *,
    edition_id: uuid.UUID,
    title_id: uuid.UUID,
    source_ids: list[uuid.UUID],
    copy_ok: bool,
    actor: Principal,
) -> uuid.UUID:
    """检查资料并登记一次建库；调用方再安排后台任务执行 run。"""
    assert actor.staff_id is not None
    ref = await gam.edition_ref(session, edition_id)
    if ref is None or ref[1] != title_id:
        raise NotFound("RUL_EDITION_NOT_FOUND", "这款桌游没有这个版本")
    ids = list(dict.fromkeys(source_ids))
    found = {
        r.id: r
        for r in await session.scalars(
            select(RuleSource).where(
                RuleSource.store_id == current_store_id(), RuleSource.id.in_(ids)
            )
        )
    }
    picked = [found[i] for i in ids if i in found]
    if len(picked) != len(ids) or any(r.title_id != title_id for r in picked):
        raise NotFound("RUL_SOURCE_NOT_FOUND", "没有这份规则资料")
    if not any(r.kind == "RULEBOOK" for r in picked):
        raise AppError("RUL_BUILD_NO_BOOK", "至少要有一份规则书", status_code=422)
    limited = []
    for r in picked:
        path = sources.path_of(r)
        if path is None:
            raise AppError(
                "RUL_BUILD_NO_FILE", "只登记了链接、没有文件的资料不能建库", status_code=422
            )
        if (await inspect(path)).copy_limited:
            limited.append(str(r.id))
    if limited and not copy_ok:
        raise AppError("RUL_BUILD_COPY", "有规则书限制复制，要先确认已取得授权", status_code=422)
    build = RuleBuild(
        id=new_id(),
        store_id=current_store_id(),
        kind="BUILD",
        title_id=title_id,
        edition_id=edition_id,
        source_ids=[str(r.id) for r in sorted(picked, key=lambda r: ORDER.index(r.kind))],
        created_by=actor.staff_id,
        created_at=clock.now(),
    )
    session.add(build)
    await audit.record(
        session,
        actor=actor,
        action="rul.build.start",
        target_type="rule_build",
        target_id=build.id,
        after={
            "edition_id": str(edition_id),
            "sources": build.source_ids,
            "copy_limited": limited,
            "copy_authorized": bool(limited),
        },
    )
    await session.flush()
    return build.id


async def inspect(path: Path) -> pdf.PdfInfo:
    try:
        return await asyncio.to_thread(pdf.read, path)
    except pdf.PdfError as e:
        text = {
            "PASSWORD": "这份 PDF 有打开密码，不能建库",
            "TOO_LONG": f"这份 PDF 超过 {pdf.MAX_PAGES} 页，不能建库",
        }.get(e.reason, "这份 PDF 打不开")
        raise AppError(f"RUL_PDF_{e.reason}", text, status_code=422) from e


async def start_test(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> uuid.UUID:
    """重新测试一份草稿。"""
    assert actor.staff_id is not None
    kb = await kbs.own_draft(session, kb_id)
    if not await kbs.tests_of(session, kb_id):
        raise AppError("RUL_KB_NO_TESTS", "这份草稿没有测试题", status_code=422)
    build = RuleBuild(
        id=new_id(),
        store_id=current_store_id(),
        kind="TEST",
        title_id=kb.title_id,
        edition_id=kb.edition_id,
        source_ids=[],
        kb_id=kb.id,
        created_by=actor.staff_id,
        created_at=clock.now(),
    )
    session.add(build)
    await session.flush()
    return build.id


async def start_lesson(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> uuid.UUID:
    """给已有的规则库起草讲稿（S24b），草稿和已发布的都可以。"""
    assert actor.staff_id is not None
    kb = await lessons.own(session, kb_id)
    build = RuleBuild(
        id=new_id(),
        store_id=current_store_id(),
        kind="LESSON",
        title_id=kb.title_id,
        edition_id=kb.edition_id,
        source_ids=[],
        kb_id=kb.id,
        created_by=actor.staff_id,
        created_at=clock.now(),
    )
    session.add(build)
    await session.flush()
    return build.id


async def purge(session: AsyncSession) -> None:
    """30 天还没做完的建库不会再接着做：结清没有结果的调用，删掉存下的回复。"""
    old = select(RuleBuild.id).where(
        RuleBuild.store_id == current_store_id(),
        RuleBuild.finished_at.is_(None),
        RuleBuild.created_at < clock.now() - timedelta(days=30),
    )
    rows = await session.scalars(select(RuleBuildCall).where(RuleBuildCall.build_id.in_(old)))
    for r in list(rows):
        if r.reply is None:
            await ledger().settle(session, ref_id=r.ref_id, actual=r.reserved_micro)
        await session.delete(r)


# ---------- 执行 ----------


async def run(build_id: uuid.UUID, actor: Principal, progress: Progress) -> dict[str, Any]:
    """返回给店长看的汇总（只有数量和编号，没有规则原文）。"""
    async with UnitOfWork() as s:
        build = await s.get(RuleBuild, build_id)
        if build is None:
            raise BuildStop("KB_GONE")
        if build.report is not None:
            return build.report
        conf, price = await get_settings(s), await get_price(s)
    meter = _Meter(build_id, actor, price, conf.build_max_micro)
    counts: dict[str, Any] = {}
    kb_id = build.kb_id
    if kb_id is None:
        if build.kind != "BUILD":
            raise BuildStop("KB_GONE")
        kb_id, counts = await _draft(build, meter, actor, progress)
    if build.kind == "LESSON":
        counts = await _lesson_only(kb_id, meter, actor, progress)
        result: dict[str, Any] = {}
    else:
        result = await _test(kb_id, build_id, meter, conf, price, progress)
    async with UnitOfWork() as s:
        done = await s.get(RuleBuild, build_id, with_for_update=True)
        if done is None:
            raise BuildStop("KB_GONE")
        done.finished_at = clock.now()
        done.report = {
            "kb_id": str(kb_id),
            **(counts or await _counts(s, kb_id)),
            **result,
            "cost_micro": done.cost_micro,
        }
        await s.execute(delete(RuleBuildCall).where(RuleBuildCall.build_id == build_id))
        return done.report


async def _counts(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    """重新测试，或建库写完草稿后中断过：数量从库里取。"""
    sections = await session.scalar(
        select(func.count()).select_from(RuleSection).where(RuleSection.kb_id == kb_id)
    )
    status = list(await session.scalars(select(RulePatch.status).where(RulePatch.kb_id == kb_id)))
    return {"sections": sections, "patches": len(status), "pending": status.count("PENDING")}


async def _pages(src: RuleSource, meter: _Meter) -> list[RulePage]:
    async with UnitOfWork() as s:
        got = list(
            await s.scalars(
                select(RulePage).where(RulePage.source_id == src.id).order_by(RulePage.page)
            )
        )
    if got:
        return got
    path = sources.path_of(src)
    if path is None:
        raise BuildStop("SOURCE_GONE")
    try:
        info = await asyncio.to_thread(pdf.read, path)
    except pdf.PdfError as e:
        raise BuildStop(f"PDF_{e.reason}") from e
    read: dict[int, ocrs.OcrPage] = {}
    todo = list(info.scanned)
    for i in range(0, len(todo), ocrs.BATCH):
        part = todo[i : i + ocrs.BATCH]
        got_pages = await meter.ocr(src.id, path, [(n, None) for n in part])
        read |= dict(zip(part, got_pages, strict=True))
    # 整页识别跳过的插图单独再读一次，给店长当草稿
    lost = [(n, r) for n in todo for r in read[n].regions if not r["table"]]
    for i in range(0, len(lost), ocrs.BATCH):
        some = lost[i : i + ocrs.BATCH]
        again = await meter.ocr(src.id, path, [(n, r["box"]) for n, r in some])
        for (_, r), x in zip(some, again, strict=True):
            r["text"] = x.text
    rows = [
        {
            "source_id": src.id,
            "page": n,
            "text": read[n].text if n in read else text,
            "ocr": n in read,
            "cut": n in read and read[n].cut,
            "regions": read[n].regions if n in read else [],
        }
        for n, text in enumerate(info.texts, start=1)
    ]
    async with UnitOfWork() as s:
        if await s.get(RuleSource, src.id, with_for_update={"read": True}) is None:
            raise BuildStop("SOURCE_GONE")
        await s.execute(insert(RulePage).values(rows).on_conflict_do_nothing())
    return [RulePage(**r) for r in rows]


async def _draft(
    build: RuleBuild, meter: _Meter, actor: Principal, progress: Progress
) -> tuple[uuid.UUID, dict[str, Any]]:
    ids = [uuid.UUID(x) for x in build.source_ids]
    async with UnitOfWork() as s:
        found = {r.id: r for r in await s.scalars(select(RuleSource).where(RuleSource.id.in_(ids)))}
        ref = await gam.edition_ref(s, build.edition_id)
        game = (await gam.title_names(s, [build.title_id])).get(build.title_id)
    if len(found) != len(ids):
        raise BuildStop("SOURCE_GONE")
    if ref is None or game is None:
        raise BuildStop("KB_GONE")
    docs = [(f"D{i}", found[x]) for i, x in enumerate(ids, start=1)]

    # 读文字
    sections: list[d.Section] = []
    ocr_pages, cut_pages = [], []
    figures: list[dict[str, Any]] = []
    texts: dict[str, list[d.Page]] = {}
    for i, (doc, src) in enumerate(docs):
        await progress(2 + 13 * i // len(docs), f"读取文字：{src.name}"[:80])
        rows = await _pages(src, meter)
        texts[doc] = [d.Page(p.page, p.text) for p in rows if p.text.strip()]
        ocr_pages += [f"{src.name} 第 {p.page} 页" for p in rows if p.ocr and p.text.strip()]
        cut_pages += [f"{src.name} 第 {p.page} 页" for p in rows if p.cut]
        figures += [
            {
                "source_id": src.id,
                "doc": doc,
                "page": p.page,
                "box": r["box"],
                "is_table": r["table"],
                "text": r["text"],
            }
            for p in rows
            for r in p.regions
        ]
    if not any(texts[doc] for doc, src in docs if src.kind == "RULEBOOK"):
        raise BuildStop("NO_TEXT")

    # 切小节
    await progress(15, "切小节")
    parts = [(doc, b) for doc, _ in docs for b in d.batches(texts[doc])]
    replies = await _all(
        [
            meter.draft(d.SPLIT, f"桌游：{game}\n\n{d.render_pages(b)}", "sections")
            for _, b in parts
        ],
        lambda n: progress(15 + 15 * n // len(parts), "切小节"),
    )
    for (doc, b), reply in zip(parts, replies, strict=True):
        sections += d.split(doc, b, reply, len(sections) + 1)

    # 补丁卡和同义词
    by_code = {s.code: s for s in sections}
    single = {doc: [s for s in sections if s.doc == doc and not s.covers] for doc, _ in docs}
    catalog = "\n".join(
        f"[{s.code}] {s.title}" for doc, src in docs if src.kind in BOOKS for s in single[doc]
    )
    jobs = []
    for doc, src in docs:
        for group in _groups(single[doc]):
            body = f"桌游：{game}\n\n资料：\n{d.render_sections(group)}"
            if src.kind in BOOKS:
                jobs.append((src, d.PITFALLS, body))
            else:
                jobs.append((src, d.NOTES, f"{body}\n\n规则书小节目录：\n{catalog}"))
    replies = await _all(
        [meter.draft(system, body, "patches") for _, system, body in jobs],
        lambda n: progress(30 + 12 * n // max(1, len(jobs)), "起草补丁卡"),
    )
    patches: list[d.Patch] = []
    synonyms: dict[str, list[str]] = {}
    words = squash("\n".join(s.text for s in sections))
    for (src, system, _), reply in zip(jobs, replies, strict=True):
        if system is d.PITFALLS:
            patches += d.pitfalls(reply, by_code, src.name)
            for names, term in d.synonyms(reply, words):
                synonyms[term] = list(dict.fromkeys([*synonyms.get(term, []), *names]))
        else:
            patches += d.notes(
                reply, by_code, src.name, "ERRATA" if src.kind == "ERRATA" else "FAQ", src.level
            )

    # 独立核对
    sure = [p for p in patches if p.ok]
    chunks = [sure[i : i + VERIFY_EACH] for i in range(0, len(sure), VERIFY_EACH)]
    replies = await _all(
        [meter.draft(d.VERIFY, d.verify_prompt(c, by_code), "results") for c in chunks],
        lambda n: progress(42 + 8 * n // max(1, len(chunks)), "核对补丁卡"),
    )
    for chunk, reply in zip(chunks, replies, strict=True):
        for p, ok in zip(chunk, d.verdicts(reply, len(chunk)), strict=True):
            p.ok = ok

    # 测试题
    await progress(50, "出测试题")
    usable = [(f"P{i:03d}", p) for i, p in enumerate(patches, start=1)]
    whole = d.render_sections([s for doc, _ in docs for s in single[doc]]) + "".join(
        f"\n\n[{c}] 补丁 · {p.basis}\n{p.text}" for c, p in usable if p.ok
    )
    codes = set(by_code) | {c for c, p in usable if p.ok}
    tests = await _make_tests(meter, game, whole, codes)

    await progress(53, "起草讲稿")
    texts_of = {s.code: f"{s.title}\n{s.text}" for s in sections}
    texts_of |= {c: p.text for c, p in usable if p.ok}
    try:
        steps = await _make_lesson(meter, game, whole, texts_of)
    except BuildStop as e:
        if e.code != "MODEL":
            raise
        steps = []  # 讲稿不是必需的，起草不出来不影响建库

    starters = [
        {"text": t.question, "kind": kind, "refs": t.refs}
        for kind in ("PITFALL", "NORMAL")
        for t in [x for x in tests if x.kind == kind and len(x.question) <= 40][:STARTERS]
    ]
    first = docs[0][1]
    data = KbFile.model_validate(
        {
            "edition_code": ref[0],
            "name": game[:64],
            "language": first.language[:16],
            "rulebook_version": (first.version or "未注明")[:32],
            "sources": [
                {
                    "doc": doc,
                    "name": src.name,
                    "origin": src.url or f"店长上传（{src.publisher}）",
                    "license_note": src.license,
                }
                for doc, src in docs
            ],
            "sections": [asdict(s) for s in sections],
            "patches": [
                {
                    "code": c,
                    "kind": p.kind,
                    "text": p.text,
                    "basis": p.basis[-128:],
                    "source_level": p.level,
                    "status": "AUTO" if p.ok else "PENDING",
                    "sections": p.sections,
                    "supersedes": p.supersedes,
                }
                for c, p in usable
            ],
            "synonyms": [{"aliases": a, "term": t} for t, a in synonyms.items()],
            "questions": starters,
            "lesson": [asdict(x) for x in steps],
        }
    )
    await progress(55, "写入草稿")
    async with UnitOfWork() as s:
        row = await s.get(RuleBuild, build.id, with_for_update=True)
        assert row is not None
        kb = await kbs.import_kb(s, data, actor=actor)
        s.add_all(
            RuleTest(id=new_id(), kb_id=kb.id, position=i, **asdict(t))
            for i, t in enumerate(tests, start=1)
        )
        s.add_all(
            RuleFigure(id=new_id(), kb_id=kb.id, position=i, **x)
            for i, x in enumerate(figures, start=1)
        )
        row.kb_id = kb.id
    return kb.id, {
        "sections": len(sections),
        "patches": len(patches),
        "pending": sum(not p.ok for p in patches),
        "lesson": len(steps),
        "ocr_pages": ocr_pages,
        "cut_pages": cut_pages,
        "figures": len(figures),
    }


def _groups(sections: list[d.Section]) -> list[list[d.Section]]:
    out: list[list[d.Section]] = []
    size = 0
    for s in sections:
        if not out or size + len(s.text) > d.BATCH_CHARS:
            out.append([])
            size = 0
        out[-1].append(s)
        size += len(s.text)
    return out


async def _all(
    work: list[Awaitable[Any]], tick: Callable[[int], Awaitable[None]] | None = None
) -> list[Any]:
    """并行做（同时几个由 _Meter 限制）；一个失败就全部停下，不再花钱。"""
    done = 0

    async def one(w: Awaitable[Any]) -> Any:
        nonlocal done
        out = await w
        done += 1
        if tick:
            await tick(done)
        return out

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one(w)) for w in work]
    except* BuildStop as e:
        stop = e.exceptions[0]
        while isinstance(stop, BaseExceptionGroup):
            stop = stop.exceptions[0]
        raise stop from None
    return [t.result() for t in tasks]


async def _make_tests(meter: _Meter, game: str, whole: str, codes: set[str]) -> list[d.Test]:
    seen: set[str] = set()
    out: list[d.Test] = []
    for kind, wanted in WANTED.items():
        got: list[d.Test] = []
        asked: list[d.Test] = []  # 包括核对后去掉的，免得再出
        for _ in range(TRIES):
            had = "\n".join(f"- {t.question}" for t in asked)
            ask = f"\n\n已经有这些题，不要重复：\n{had}" if had else ""
            body = f"桌游：{game}\n\n资料：\n{whole}{ask}"
            n = wanted - len(got) + (SPARE if kind == "NONE" else 0)
            reply = await meter.draft(d.tests_prompt(kind, n), body, "tests")
            new = d.tests(reply, kind, codes, seen)[:n]
            asked += new
            if kind == "NONE" and new:
                check = await meter.draft(d.ABSENT, d.absent_prompt(new, whole), "results")
                ok = d.verdicts(check, len(new))
                new = [t for t, fine in zip(new, ok, strict=True) if fine]
            got = (got + new)[:wanted]
            if len(got) >= AT_LEAST[kind]:
                break
        if len(got) < AT_LEAST[kind]:
            raise BuildStop("FEW_TESTS")
        out += got
    return out


async def _make_lesson(meter: _Meter, game: str, whole: str, texts: dict[str, str]) -> list[d.Step]:
    """起草讲稿并独立核对。有意见的也留着，写明原因，由店长决定。"""
    reply = await meter.draft(d.LESSON, f"桌游：{game}\n\n资料：\n{whole}", "steps")
    steps = d.lesson(reply, texts)
    chunks = [steps[i : i + VERIFY_EACH] for i in range(0, len(steps), VERIFY_EACH)]
    replies = await _all(
        [meter.draft(d.VERIFY, d.lesson_verify_prompt(c, texts), "results") for c in chunks]
    )
    for chunk, got in zip(chunks, replies, strict=True):
        for x, why in zip(chunk, d.objections(got, len(chunk)), strict=True):
            x.note = x.note or why
    return steps


async def _lesson_only(
    kb_id: uuid.UUID, meter: _Meter, actor: Principal, progress: Progress
) -> dict[str, Any]:
    await progress(10, "起草讲稿")
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None:
            raise BuildStop("KB_GONE")
        index = await load_index(s, kb)
    texts = {c: f"{x.title}\n{x.text}" for c, x in index.docs.items()}
    steps = await _make_lesson(meter, index.name, index.full_text, texts)
    await progress(95, "写入讲稿")
    async with UnitOfWork() as s:
        try:
            files = [LessonFile(**asdict(x)) for x in steps]
            count = await lessons.replace(s, kb_id, files, actor=actor)
        except AppError as e:  # 起草期间被删除或退役
            raise BuildStop("KB_GONE") from e
    if not count:
        raise BuildStop("NO_LESSON")
    return {"lesson": count}


# ---------- 测试 ----------


def _answer(c: Checked) -> dict[str, Any]:
    return {
        "reason": c.reason,
        "conclusion": c.conclusion,
        "answer": c.answer,
        "details": [{"label": a, "text": b} for a, b in c.details],
        "cites": list(dict.fromkeys(x.label for x in c.cites)),
    }


def _by_rule(kind: str, answers: list[dict[str, Any]]) -> tuple[str, str] | None:
    """不需要模型就能判的：出错、没找到、没有答案的题。"""
    if any(a["reason"] == "ERROR" for a in answers):
        return "BROKEN", "提问出错，没有得到结果"
    found = [a["reason"] == ANSWERED for a in answers]
    if kind == "NONE":
        if not any(found) and any(a["reason"] == UNSURE for a in answers):
            return "MISS", "两次核对的结果不一样"
        return ("WRONG", "规则没写，却给出了答案") if any(found) else ("RIGHT", "如实说明没有写到")
    if not any(found):
        return "MISS", "没有找到答案"
    return None


async def _test(
    kb_id: uuid.UUID,
    build_id: uuid.UUID,
    meter: _Meter,
    conf: RulSettings,
    price: LlmPrice,
    progress: Progress,
) -> dict[str, Any]:
    await progress(58, "测试答题")
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None:
            raise BuildStop("KB_GONE")
        revision = kb.revision
        index = await load_index(s, kb)
        tests = await kbs.tests_of(s, kb_id)

    async def ask(t: RuleTest, n: int) -> dict[str, Any]:
        # 标记里带上内容版本：改过草稿后接着跑，不能用旧回答
        model = meter.tagged(f"ask/{revision}/{t.id}/{n}")
        checked, _, _, failed = await answer_once(conf, price, index, t.question, model)
        return {**_answer(checked), "reason": "ERROR"} if failed else _answer(checked)

    total = len(tests) * RUNS
    flat = await _all(
        [ask(t, n) for t in tests for n in range(RUNS)],
        lambda n: progress(58 + 30 * n // total, f"测试答题 {n}/{total}"),
    )
    answers = {t.id: flat[i * RUNS : (i + 1) * RUNS] for i, t in enumerate(tests)}
    grades = {t.id: _by_rule(t.kind, answers[t.id]) for t in tests}
    todo = [t for t in tests if grades[t.id] is None]
    chunks = [todo[i : i + JUDGE_EACH] for i in range(0, len(todo), JUDGE_EACH)]
    replies = await _all(
        [
            meter.tagged(f"judge/{revision}").draft(
                d.JUDGE, _judge_prompt(c, answers, index), "results"
            )
            for c in chunks
        ],
        lambda n: progress(88 + 10 * n // max(1, len(chunks)), "初步判分"),
    )
    for chunk, reply in zip(chunks, replies, strict=True):
        for t, g in zip(chunk, d.grades(reply, len(chunk)), strict=True):
            # 判分没给出结果的，留给店长判，先算没答对
            g = g or ("MISS", "模型没有给出判定，请店长判断")
            if any(a["reason"] != ANSWERED for a in answers[t.id]) and WORSE[g[0]] < WORSE["MISS"]:
                g = ("MISS", "几次提问里有没找到答案的")
            grades[t.id] = g
    async with UnitOfWork() as s:
        fresh = await s.get(RuleKb, kb_id, with_for_update=True)
        if fresh is None:
            raise BuildStop("KB_GONE")
        if fresh.revision != revision:
            raise BuildStop("CHANGED")  # 测试期间草稿又改了，结果不能用
        for t in tests:
            grade = grades[t.id]
            assert grade is not None
            await s.execute(
                update(RuleTest)
                .where(RuleTest.id == t.id)
                .values(
                    answers=answers[t.id],
                    model_grade=grade[0],
                    model_note=grade[1],
                    staff_grade=None,
                    reviewed_at=None,
                )
            )
        await s.flush()
        result = await kbs.refresh_eval(s, fresh, engine_name(fresh.format))
        fresh.tested_revision = revision
        return {"tests": len(tests), "passed": result.passed, "counts": result.counts}


def _judge_prompt(
    tests: list[RuleTest], answers: dict[uuid.UUID, list[dict[str, Any]]], index: KbIndex
) -> str:
    out = []
    for n, t in enumerate(tests, start=1):
        # 被引用的小节如果有补丁卡，一起给出：勘误以补丁为准
        refs = set(t.refs)
        docs = [
            x
            for x in index.docs.values()
            if x.code in refs or (x.is_patch and refs & set(x.sections))
        ]
        said = "\n".join(
            f"回答 {i}："
            + "。".join(
                x
                for x in (
                    a["conclusion"],
                    a["answer"],
                    *(f"{y['label']}：{y['text']}" for y in a["details"]),
                )
                if x
            )
            for i, a in enumerate(answers[t.id], start=1)
            if a["reason"] == ANSWERED
        )
        material = "\n\n".join(x.render() for x in docs)
        out.append(f"第 {n} 题：{t.question}\n原文：\n{material}\n标准答案：{t.expect}\n{said}")
    return "\n\n———\n\n".join(out)
