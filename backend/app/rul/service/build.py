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
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.plt.service.llm_price import LlmPrice, get_price, max_tokens_in
from app.rul.adapters import llm as llms
from app.rul.adapters import ocr as ocrs
from app.rul.adapters import pdf
from app.rul.layout import prose
from app.rul.models import (
    ANSWERED,
    UNSURE,
    WHOLE,
    RuleBuild,
    RuleBuildCall,
    RuleFigure,
    RuleKb,
    RuleLessonStep,
    RuleLessonTest,
    RulePage,
    RulePatch,
    RuleSection,
    RuleSource,
    RuleTest,
)
from app.rul.schemas import BookChoice, BuildExpansion, KbFile, LessonFile, RoleFile, RulSettings
from app.rul.service import compose as c
from app.rul.service import drafting as d
from app.rul.service import kb as kbs
from app.rul.service import lesson as lessons
from app.rul.service import lesson_path as paths
from app.rul.service import sources, whole
from app.rul.service.answer import Checked
from app.rul.service.ask import answer_once, engine_name
from app.rul.service.budget import BudgetExceeded, ledger
from app.rul.service.lesson_path import Situation
from app.rul.service.retrieval import Doc, KbIndex, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import squash
from app.str import service as str_service

log = logging.getLogger(__name__)

PARALLEL = 4
RUNS = 3  # 每题问几次，取最差（S24a plan §8）
TRIES = 3
DRAFT_TOKENS, DRAFT_SECONDS = 32_000, 300  # 含思考
PACK_TOKENS = 200_000  # 整本规则的长度上限（spec §4，占位）
# COMBO 是要合并几条规则或计算的普通题
WANTED = {"PITFALL": 12, "NORMAL": 14, "COMBO": 8, "NONE": 10}
AT_LEAST = {"PITFALL": 10, "NORMAL": 12, "COMBO": 6, "NONE": 8}
EXT_WANTED = 2  # 每个扩展出几题，至少 1 题
VERIFY_EACH, JUDGE_EACH, UNITS_EACH = 6, 5, 8
QUIZ_PLAYERS = 4
SPARE = 4  # "没写到"的题多出几道，核对时会去掉其实写了的
STARTERS = 6  # 常问问题：易错点、普通各取几条
ORDER = ("RULEBOOK", "GLOSSARY", "ERRATA", "FAQ", "REPLY")
WORSE = {"RIGHT": 0, "MISS": 1, "WRONG": 2, "BROKEN": 3}

Progress = Callable[[int, str], Awaitable[None]]


class BuildStop(Exception):
    """不能继续。code 给界面翻译：

    BUDGET、MODEL、OCR、NO_TEXT、BOOK_TOO_LONG、PICK_BOOK（中英文规则书要先选一份）、SOURCE_GONE、FEW_TESTS、NO_LESSON、LESSON_CHANGED（起草期间店长确认过讲解）、KB_GONE、PDF_*。"""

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
        self._asked: Counter[tuple[str, ...]] = Counter()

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
        parts = (self.name, self.salt, system, user, *([effort] if effort else ()))
        # 核对时会把同样的话再问一遍（S34 §5），要真的再答，不能拿到第一次存下的回复
        nth = self._asked[parts]
        key = hashlib.sha256("\0".join((*parts, *([str(nth)] if nth else ()))).encode()).hexdigest()
        async with self._slots:
            for left in reversed(range(TRIES)):
                # 临调用才算：排队和重试期间可能从非高峰进入高峰（S34）
                worst = self.price.hold_micro(max_tokens_in(system, user), max_tokens)
                got = await self._hold(key, worst)
                if isinstance(got, str):
                    self._asked[parts] += 1
                    return llms.LlmReply(got, 0, 0, 0)
                # 没有明确结果（取消、超时）时按最大值结算
                cost, text = worst, None
                try:
                    r = await llms.rules_llm().complete(
                        system, user, max_tokens=max_tokens, timeout=timeout, effort=effort
                    )
                    cost = self.price.cost_micro(r.tokens_in, r.tokens_cached, r.tokens_out)
                    text = r.text
                    self._asked[parts] += 1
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

    async def draft(
        self, system: str, user: str, key: str, *, effort: llms.Effort = "low"
    ) -> dict[str, Any]:
        """system 是资料，user 是任务。要一段 JSON，key 是必须有的数组。结构不对就换个标记再要。"""
        for n in range(TRIES):
            model = self.tagged(f"{self.salt}/{n}") if n else self
            try:
                r = await model.complete(
                    system,
                    user,
                    max_tokens=DRAFT_TOKENS,
                    timeout=DRAFT_SECONDS,
                    effort=effort,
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
    expansions: dict[uuid.UUID, BuildExpansion] | None = None,
    actor: Principal,
) -> uuid.UUID:
    """检查资料并登记一次建库；调用方再安排后台任务执行 run。expansions：哪份资料属于哪个扩展。"""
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
    exts, titles = await _expansions(session, title_id, expansions or {})
    if len(picked) != len(ids) or any(r.title_id not in (title_id, *titles) for r in picked):
        raise NotFound("RUL_SOURCE_NOT_FOUND", "没有这份规则资料")
    of_ext = {i for e in exts for i in e["source_ids"]}
    if any(r.title_id != title_id and str(r.id) not in of_ext for r in picked):
        raise AppError("RUL_BUILD_EXT", "扩展的资料要标明属于哪个扩展", status_code=422)
    if not any(r.kind == "RULEBOOK" and str(r.id) not in of_ext for r in picked):
        raise AppError("RUL_BUILD_NO_BOOK", "至少要有一份基础版的规则书", status_code=422)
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
        exts=exts,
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


async def _expansions(
    session: AsyncSession, title_id: uuid.UUID, wanted: dict[uuid.UUID, BuildExpansion]
) -> tuple[list[dict[str, Any]], set[uuid.UUID]]:
    """同一个扩展的资料归到一起。返回 (rule_build.exts, 这些扩展的作品 ID)。"""
    out: dict[str, dict[str, Any]] = {}
    titles = set()
    for source, x in wanted.items():
        code, name = None, x.name
        if x.edition_id is not None:
            ref = await gam.expansion_ref(session, x.edition_id, title_id)
            if ref is None:
                raise NotFound("RUL_EDITION_NOT_FOUND", "这款桌游没有这个扩展")
            code, title, name = ref
            titles.add(title)
        assert name is not None
        row = out.setdefault(
            code or name,
            {"key": f"E{len(out) + 1}", "name": name[:64], "edition_code": code, "source_ids": []},
        )
        row["source_ids"].append(str(source))
    return list(out.values()), titles


async def book_choice(session: AsyncSession, build_id: uuid.UUID) -> BookChoice:
    """中英文规则书的差别，给店长选用哪一份。"""
    build = await session.get(RuleBuild, build_id)
    if build is None or build.store_id != current_store_id() or build.comparison is None:
        raise NotFound("RUL_BUILD_NO_CHOICE", "这次建库没有要选的规则书")
    return BookChoice(**build.comparison, book=build.book)  # type: ignore[arg-type]


async def pick_book(
    session: AsyncSession, build_id: uuid.UUID, book: str, *, actor: Principal
) -> None:
    """选定当正文的那一份；另一份只用来收集叫法。写好草稿后不能再改。"""
    build = await session.get(RuleBuild, build_id, with_for_update=True)
    if build is None or build.store_id != current_store_id() or build.comparison is None:
        raise NotFound("RUL_BUILD_NO_CHOICE", "这次建库没有要选的规则书")
    if build.kb_id is not None or build.finished_at is not None:
        raise Conflict("RUL_BUILD_CHOSEN", "草稿已经写好，不能再换规则书")
    build.book = book
    await audit.record(
        session,
        actor=actor,
        action="rul.build.pick_book",
        target_type="rule_build",
        target_id=build.id,
        after={"book": book},
    )
    await session.flush()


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


async def start_lesson(
    session: AsyncSession, kb_id: uuid.UUID, *, quiz: bool = False, actor: Principal
) -> uuid.UUID:
    """给已有的规则库起草讲解（S24b、S31），草稿和已发布的都可以。quiz：只做学完测试。"""
    assert actor.staff_id is not None
    kb = await lessons.own(session, kb_id)
    build = RuleBuild(
        id=new_id(),
        store_id=current_store_id(),
        kind="QUIZ" if quiz else "LESSON",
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
        kb_id, counts = await _draft(build, meter, conf, actor, progress)
    if build.kind == "LESSON":
        counts = await _lesson_only(kb_id, build_id, meter, actor, progress)
        result: dict[str, Any] = {}
    elif build.kind == "QUIZ":
        counts, result = await _quiz(kb_id, meter, progress), {}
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


async def _pictures(
    src: RuleSource, rows: list[RulePage], conf: RulSettings
) -> dict[int, list[dict[str, Any]]]:
    """有文字的页里面积较大的图片，格式同 RulePage.regions。每次建库重新找，不花钱；
    以前读过的规则书也能补上。不自动识别，由店长决定（S29）。"""
    path = sources.path_of(src)
    if path is None:
        raise BuildStop("SOURCE_GONE")
    try:
        found = await asyncio.to_thread(
            pdf.pictures,
            path,
            [p.page for p in rows if not p.ocr],
            conf.picture_min_percent,
            conf.picture_max_percent,
        )
    except pdf.PdfError as e:
        raise BuildStop(f"PDF_{e.reason}") from e
    return {
        n: [{"table": False, "box": b, "text": ""} for b in boxes] for n, boxes in found.items()
    }


@dataclass
class _Doc:
    """一份资料：doc 是它在规则库里的编号，ext 是它属于的扩展。"""

    src: RuleSource
    pages: list[d.Page]
    ext: str | None
    doc: str = ""
    sections: list[d.Section] = field(default_factory=list)


def _number(docs: list[_Doc]) -> None:
    prefixes = c.prefixes(x.src.kind for x in docs)
    for i, (x, prefix) in enumerate(zip(docs, prefixes, strict=True), start=1):
        x.doc = f"D{i}"
        x.sections = c.split(x.doc, prefix, x.pages, x.ext)


def _material(game: str, docs: list[_Doc], exts: dict[str, str]) -> str:
    """整份资料，放在每次调用的最前面，一字不变。"""
    rows = [
        Doc(s.code, "", s.title, s.text, doc=s.doc, ext=exts.get(s.ext or "", ""))
        for x in docs
        for s in x.sections
    ]
    text = whole.book_text(rows, [_source(x) for x in docs], exts.values())
    return f"{c.MATERIAL}\n\n桌游：{game}\n\n{text}"


def _source(x: _Doc) -> dict[str, Any]:
    return {
        "doc": x.doc,
        "name": x.src.name,
        "origin": x.src.url or f"店长上传（{x.src.publisher}）",
        "license_note": x.src.license,
        "kind": x.src.kind,
        "version": x.src.version,
    }


def _both_languages(docs: list[_Doc]) -> tuple[list[_Doc], list[_Doc]]:
    """基础规则或同一个扩展同时有中文和外文规则书时，返回这些规则书：(中文, 外文)。"""
    groups: dict[str | None, tuple[list[_Doc], list[_Doc]]] = {}
    for x in docs:
        if x.src.kind == "RULEBOOK" and x.pages:
            pair = groups.setdefault(x.ext, ([], []))
            pair[0 if c.is_chinese(x.pages) else 1].append(x)
    both = [p for p in groups.values() if p[0] and p[1]]
    return [x for zh, _ in both for x in zh], [x for _, other in both for x in other]


async def _choose(
    build: RuleBuild, meter: _Meter, game: str, docs: list[_Doc], exts: dict[str, str]
) -> tuple[list[_Doc], list[_Doc]]:
    """返回 (当正文的资料, 只用来收集叫法的)。中英文都有时，列出差别，等店长选定才继续。"""
    zh, other = _both_languages(docs)
    if not zh:
        return docs, []
    if build.book is None:
        if build.comparison is None:
            both = [x for x in docs if x in zh or x in other]
            found = await meter.draft(_material(game, both, exts), c.COMPARE, "diffs")
            names = {x.doc: x.src.name for x in both}
            by_code = {s.code: s for x in both for s in x.sections}
            result = c.Comparison(
                [x.src.name for x in zh],
                [x.src.name for x in other],
                c.diffs(found, by_code, names),
            )
            async with UnitOfWork() as s:
                await s.execute(
                    update(RuleBuild)
                    .where(RuleBuild.id == build.id)
                    .values(comparison=asdict(result))
                )
        raise BuildStop("PICK_BOOK")
    unused = other if build.book == "ZH" else zh
    return [x for x in docs if x not in unused], unused


async def _read(
    ids: list[uuid.UUID],
    build: RuleBuild,
    meter: _Meter,
    conf: RulSettings,
    progress: Progress,
) -> tuple[list[_Doc], dict[str, Any], list[dict[str, Any]]]:
    async with UnitOfWork() as s:
        found = {r.id: r for r in await s.scalars(select(RuleSource).where(RuleSource.id.in_(ids)))}
    if len(found) != len(ids):
        raise BuildStop("SOURCE_GONE")
    owner = {uuid.UUID(i): e["key"] for e in build.exts for i in e["source_ids"]}
    docs, figures = [], []
    ocr_pages: list[str] = []
    cut_pages: list[str] = []
    for i, x in enumerate(ids):
        src = found[x]
        await progress(2 + 13 * i // len(ids), f"读取文字：{src.name}"[:80])
        rows = await _pages(src, meter)
        pictures = await _pictures(src, rows, conf)
        pages = [d.Page(p.page, p.text) for p in rows if p.text.strip()]
        docs.append(_Doc(src, pages, owner.get(x)))
        ocr_pages += [f"{src.name} 第 {p.page} 页" for p in rows if p.ocr and p.text.strip()]
        cut_pages += [f"{src.name} 第 {p.page} 页" for p in rows if p.cut]
        figures += [
            {
                "source_id": src.id,
                "page": p.page,
                "box": r["box"],
                "is_table": r["table"],
                "text": r["text"],
            }
            for p in rows
            for r in (p.regions if p.ocr else pictures.get(p.page, []))
        ]
    return docs, {"ocr_pages": ocr_pages, "cut_pages": cut_pages}, figures


async def _draft(
    build: RuleBuild, meter: _Meter, conf: RulSettings, actor: Principal, progress: Progress
) -> tuple[uuid.UUID, dict[str, Any]]:
    async with UnitOfWork() as s:
        ref = await gam.edition_ref(s, build.edition_id)
        game = (await gam.title_names(s, [build.title_id])).get(build.title_id)
    if ref is None or game is None:
        raise BuildStop("KB_GONE")
    ids = [uuid.UUID(x) for x in build.source_ids]
    docs, pages, figures = await _read(ids, build, meter, conf, progress)
    exts = {e["key"]: e["name"] for e in build.exts}
    if not any(x.pages for x in docs if x.src.kind == "RULEBOOK" and x.ext is None):
        raise BuildStop("NO_TEXT")

    await progress(15, "分段")
    _number(docs)
    if c.tokens(_material(game, docs, exts)) > PACK_TOKENS * (2 if _both_languages(docs)[0] else 1):
        raise BuildStop("BOOK_TOO_LONG")
    docs, unused = await _choose(build, meter, game, docs, exts)
    _number(docs)
    # 设计师的回复不是正式规则：不进正文，写成待确认的补丁卡
    official = [x for x in docs if x.src.kind != "REPLY"]
    book = _material(game, official, exts)
    if c.tokens(book) > PACK_TOKENS:
        raise BuildStop("BOOK_TOO_LONG")
    names = {x.doc: x.src.name for x in docs}
    by_code = {s.code: s for x in official for s in x.sections}

    # 先单独做一次，把资料放进服务商的缓存，后面几次就便宜了
    await progress(20, "起草易错点")
    patches = c.pitfalls(await meter.draft(book, c.PITFALLS, "patches"), by_code, names)
    await progress(28, "整理译名，找没写清楚的地方")
    replies = [x for x in docs if x.src.kind == "REPLY"]
    others = "\n\n".join(p.text for x in unused for p in x.pages)
    term, point, *noted = await _all(
        [
            meter.draft(book, c.TERMS + (c.OTHER_BOOK + others if others else ""), "synonyms"),
            meter.draft(book, c.POINTS, "points"),
            *(
                meter.draft(
                    book, f"{d.NOTES}\n\n资料：\n{d.render_sections(x.sections)}", "patches"
                )
                for x in replies
            ),
        ]
    )
    synonyms = c.terms(term, squash("\n".join(s.text for s in by_code.values())))

    await progress(36, "核对易错点")
    # 按核对意见逐条重写一次，仍不通过的才留给店长
    wrong = await _verify(meter, book, patches)
    fixes = await _all([meter.draft(book, c.fix_prompt(p, why), "patches") for p, why in wrong])
    again = [next(iter(c.pitfalls(x, by_code, names)), None) for x in fixes]
    await _verify(meter, book, [p for p in again if p is not None])
    fixed = {id(p): new for (p, _), new in zip(wrong, again, strict=True) if new and new.ok}
    patches = [fixed.get(id(p), p) for p in patches]
    patches += c.points(point, by_code, names)
    for x, reply in zip(replies, noted, strict=True):
        own = {s.code: s for s in x.sections}
        for p in d.notes(reply, by_code | own, x.src.name, "FAQ", x.src.level):
            # 只能挂靠正文；看不出讲的是哪一段时先挂在开头，店长确认时再改
            p.sections = [r for r in p.sections if r in by_code] or [next(iter(by_code))]
            p.supersedes = [o for o in p.supersedes if o["section"] in by_code]
            patches.append(p)

    # 测试题
    await progress(44, "出测试题")
    usable = [(f"P{i:03d}", p) for i, p in enumerate(patches, start=1)]
    notes = "\n".join(f"[{code}] 易错点：{p.text}" for code, p in usable if p.ok)
    extra = f"\n\n补充的易错点（也可以作依据）：\n{notes}" if notes else ""
    codes = set(by_code) | {code for code, p in usable if p.ok}
    of_ext = {
        k: {s.code for s in by_code.values() if s.ext == k}
        for k in exts
        if any(s.ext == k for s in by_code.values())
    }
    tests = await _make_tests(meter, book, extra, codes, {exts[k]: v for k, v in of_ext.items()})

    await progress(53, "起草讲解")
    texts = {s.code: f"{s.title}\n{s.text}" for s in by_code.values()}
    texts |= {code: p.text for code, p in usable if p.ok}
    try:
        steps, roles = await _make_lesson(meter, book, extra, texts, exts)
    except BuildStop as e:
        if e.code != "MODEL":
            raise
        steps, roles = [], []  # 讲解不是必需的，起草不出来不影响建库

    starters = [
        {"text": t.question, "kind": kind, "refs": t.refs}
        for kind in ("PITFALL", "NORMAL")
        for t in [x for x in tests if x.kind == kind and len(x.question) <= 40][:STARTERS]
    ]
    first = next(x.src for x in docs if x.src.kind == "RULEBOOK" and x.ext is None)
    data = KbFile.model_validate(
        {
            "edition_code": ref[0],
            "name": game[:64],
            "language": first.language[:16],
            "rulebook_version": (first.version or "未注明")[:32],
            "format": WHOLE,
            "includes": [
                {"key": e["key"], "name": e["name"], "edition_code": e["edition_code"]}
                for e in build.exts
            ],
            "sources": [_source(x) for x in docs],
            "sections": [asdict(s) for s in by_code.values()],
            "patches": [
                {
                    "code": code,
                    "kind": p.kind,
                    "text": p.text,
                    "basis": p.basis[-128:],
                    "source_level": p.level,
                    "status": "AUTO" if p.ok else "PENDING",
                    "sections": p.sections,
                    "supersedes": p.supersedes,
                }
                for code, p in usable
            ],
            "synonyms": [{"aliases": a, "term": t} for t, a in synonyms.items()],
            "questions": starters,
            "roles": [x.model_dump() for x in roles],
            "lesson": [x.model_dump() for x in steps],
        }
    )
    of_src = {x.src.id: x.doc for x in official}
    figures = [f | {"doc": of_src[f["source_id"]]} for f in figures if f["source_id"] in of_src]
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
        "sections": len(by_code),
        "patches": len(patches),
        "pending": sum(not p.ok for p in patches),
        "terms": len(synonyms),
        "lesson": len(steps),
        "figures": len(figures),
        **pages,
    }


async def _verify(meter: _Meter, book: str, found: list[d.Patch]) -> list[tuple[d.Patch, str]]:
    """独立核对程序检查过的那些；返回没通过的和原因。"""
    sure = [p for p in found if p.ok]
    chunks = [sure[i : i + VERIFY_EACH] for i in range(0, len(sure), VERIFY_EACH)]
    replies = await _all([meter.draft(book, c.verify_prompt(x), "results") for x in chunks])
    wrong = []
    for chunk, reply in zip(chunks, replies, strict=True):
        for p, why in zip(chunk, d.objections(reply, len(chunk)), strict=True):
            if why is not None:
                p.ok = False
                wrong.append((p, why))
    return wrong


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


async def _make_tests(
    meter: _Meter, book: str, extra: str, codes: set[str], exts: dict[str, set[str]]
) -> list[d.Test]:
    """exts：扩展名 → 只属于它的段落编号；每个扩展至少一题，依据必须是它自己的段落。"""
    seen: set[str] = set()
    out: list[d.Test] = []
    plan = [(kind, "", wanted, codes) for kind, wanted in WANTED.items()]
    plan += [("EXT", name, EXT_WANTED, own) for name, own in exts.items()]
    for kind, ext, wanted, allowed in plan:
        least = AT_LEAST.get(kind, 1)
        got: list[d.Test] = []
        asked: list[d.Test] = []  # 包括核对后去掉的，免得再出
        for _ in range(TRIES):
            n = wanted - len(got) + (SPARE if kind == "NONE" else 0)
            ask = c.tests_prompt(kind, n, ext=ext, had=[t.question for t in [*out, *asked]]) + extra
            # 组合题要算数，用高强度思考，标准答案才可靠
            effort: llms.Effort = "high" if kind == "COMBO" else "low"
            reply = await meter.draft(book, ask, "tests", effort=effort)
            saved = kind if kind in ("PITFALL", "NONE") else "NORMAL"
            new = d.tests(reply, saved, allowed, seen)[:n]
            asked += new
            if kind == "NONE" and new:
                check = await meter.draft(book, c.absent_prompt(new), "results")
                ok = d.verdicts(check, len(new))
                new = [t for t, fine in zip(new, ok, strict=True) if fine]
            got = (got + new)[:wanted]
            if len(got) >= least:
                break
        if len(got) < least:
            raise BuildStop("FEW_TESTS")
        out += got
    return out


async def _make_lesson(
    meter: _Meter, book: str, extra: str, texts: dict[str, str], exts: dict[str, str]
) -> tuple[list[LessonFile], list[RoleFile]]:
    """先列角色和目录，再分批写单元，最后独立核对。有意见的也留着，写明原因，由店长决定。"""
    keys = "\n\n扩展的 key：" + "；".join(f"{k} = {v}" for k, v in exts.items()) if exts else ""
    plan, roles = d.outline(
        await meter.draft(book, d.OUTLINE + keys + extra, "units"), texts, set(exts)
    )
    names = exts | {r.code: r.name for r in roles}
    chunks = [plan[i : i + UNITS_EACH] for i in range(0, len(plan), UNITS_EACH)]
    written = await _all(
        [meter.draft(book, d.units_prompt(x, names) + extra, "steps") for x in chunks]
    )
    steps = [
        x for got, items in zip(written, chunks, strict=True) for x in d.units(got, items, texts)
    ]
    chunks = [steps[i : i + VERIFY_EACH] for i in range(0, len(steps), VERIFY_EACH)]
    replies = await _all(
        [
            meter.draft(book, f"{c.VERIFY}\n\n{d.lesson_verify_prompt(x, texts, names)}", "results")
            for x in chunks
        ]
    )
    for chunk, got in zip(chunks, replies, strict=True):
        for x, why in zip(chunk, d.objections(got, len(chunk)), strict=True):
            x.note = x.note or why
    used = {r for x in steps for r in x.when.roles}
    return steps, [r for r in roles if r.code in used]


def _saved_material(index: KbIndex) -> str:
    """已经建好的规则库的整份资料。"""
    return f"{c.MATERIAL}\n\n桌游：{index.name}\n\n" + (
        whole.pack(index) if index.whole else index.full_text
    )


async def _lesson_only(
    kb_id: uuid.UUID, build_id: uuid.UUID, meter: _Meter, actor: Principal, progress: Progress
) -> dict[str, Any]:
    """写入和"已写入"的记号一起提交：重试时不再写一遍，店长已经改好的不会被草稿盖掉。"""
    async with UnitOfWork() as s:
        build = await s.get(RuleBuild, build_id)
        written = build.lesson_written if build else None
    count = written or await _write_lesson(kb_id, build_id, meter, actor, progress)
    try:
        return {"lesson": count, **await _quiz(kb_id, meter, progress)}
    except BuildStop as e:
        # 讲解已经写好了；测试没做完只提示，店长可以单独再测
        return {"lesson": count, "quiz": {}, "quiz_stop": e.code}


async def _not_confirmed_since(session: AsyncSession, kb_id: uuid.UUID, build: RuleBuild) -> None:
    """旧任务失败后重试，或起草期间店长又改过：不盖掉，要换草稿就重新发起。"""
    done = [x.confirmed_at for x in await lessons.steps_of(session, kb_id) if x.confirmed_at]
    if any(at > build.created_at for at in done):
        raise BuildStop("LESSON_CHANGED")


async def _write_lesson(
    kb_id: uuid.UUID, build_id: uuid.UUID, meter: _Meter, actor: Principal, progress: Progress
) -> int:
    await progress(10, "起草讲解")
    async with UnitOfWork() as s:
        kb, build = await s.get(RuleKb, kb_id), await s.get(RuleBuild, build_id)
        if kb is None or build is None:
            raise BuildStop("KB_GONE")
        await _not_confirmed_since(s, kb_id, build)  # 先查一次，免得白花模型费用
        index = await load_index(s, kb)
        exts = {x["key"]: x["name"] for x in kb.includes}
    texts = {code: f"{x.title}\n{x.text}" for code, x in index.docs.items()}
    steps, roles = await _make_lesson(meter, _saved_material(index), "", texts, exts)
    await progress(70, "写入讲解")
    async with UnitOfWork() as s:
        build = await s.get(RuleBuild, build_id)
        if build is None or await s.get(RuleKb, kb_id, with_for_update=True) is None:
            raise BuildStop("KB_GONE")
        await _not_confirmed_since(s, kb_id, build)
        try:
            count = await lessons.replace(s, kb_id, steps, roles, actor=actor)
        except AppError as e:  # 起草期间被删除或退役
            raise BuildStop("KB_GONE") from e
        if count:
            build.lesson_written = count
    if not count:
        raise BuildStop("NO_LESSON")
    return count


async def _quiz(kb_id: uuid.UUID, meter: _Meter, progress: Progress) -> dict[str, Any]:
    """学完会不会（S31 spec §8）：模型只看开局前的单元作答，再对照规则判分。

    答错的，用到的单元退回待确认；答不出的只列给店长。和发布前测试分开，不影响发布。
    """
    await progress(75, "学完测试")
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None:
            raise BuildStop("KB_GONE")
        index = await load_index(s, kb)
        steps = await lessons.steps_of(s, kb_id)
        tests = await lessons.quiz_of(s, kb_id)
        seats = await lessons.players_of(s, kb, frozenset())
    if not tests:
        # 没有现成的题：按基础版、人数最合适的一种来出
        order = sorted(sorted(seats.counts), key=lambda n: abs(n - QUIZ_PLAYERS))
        at = next((x for n in order if not paths.route(steps, x := Situation(n)).missing), None)
        if at is None:
            return {"quiz": {}}  # 还没有一条完整的路线，后台的缺项检查会列出来
        asked = f"{d.QUIZ}\n\n按 {at.players} 人、不带扩展来出。"
        found = d.quiz(await meter.draft(_saved_material(index), asked, "quiz"), index.docs)
        tests = [
            RuleLessonTest(
                id=new_id(),
                kb_id=kb_id,
                position=i,
                question=q,
                expect=expect,
                refs=refs,
                when={"players": at.players, "exts": []},
            )
            for i, (q, expect, refs) in enumerate(found, start=1)
        ]
    # 题目按桌况分组，每组只给那种桌况的开局前单元
    groups: dict[tuple[int, tuple[str, ...]], list[RuleLessonTest]] = {}
    for t in tests:
        groups.setdefault((t.when["players"], tuple(t.when.get("exts") or ())), []).append(t)
    said: dict[uuid.UUID, str | None] = {}
    basis: dict[uuid.UUID, list[RuleLessonStep]] = {}
    tag = "/".join(paths.rev(x) for x in steps)  # 讲解改过后重新测，不能用旧回答
    model = meter.tagged(hashlib.sha256(tag.encode()).hexdigest()[:16])
    for (players, exts), group in groups.items():
        told = [
            x
            for x in paths.choose(steps, Situation(players, frozenset(exts)))
            if x.stage == paths.OPENING and x.kind != "DEMO"  # 第一回合可以不看
        ]
        user = d.learned_prompt(
            [(x.title, prose(x.text), x.example and prose(x.example)) for x in told],
            [t.question for t in group],
        )
        reply = await model.draft(d.LEARNED, user, "answers")
        for t, (answer, used) in zip(group, d.learned(reply, len(group), len(told)), strict=True):
            said[t.id] = answer
            basis[t.id] = [told[i - 1] for i in used] or [
                x for x in told if set(x.refs) & set(t.refs)
            ]
    await progress(88, "学完测试判分")
    grades = {t.id: ("MISS", "讲解里没有写到") for t in tests if said[t.id] is None}
    todo = [t for t in tests if t.id not in grades]
    answers: dict[uuid.UUID, list[dict[str, Any]]] = {
        t.id: [{"reason": ANSWERED, "conclusion": "", "answer": said[t.id], "details": []}]
        for t in todo
    }
    chunks = [todo[i : i + JUDGE_EACH] for i in range(0, len(todo), JUDGE_EACH)]
    replies = await _all([model.draft(*judge_prompt(x, answers, index), "results") for x in chunks])
    for chunk, reply in zip(chunks, replies, strict=True):
        for t, g in zip(chunk, d.grades(reply, len(chunk)), strict=True):
            grades[t.id] = g or ("MISS", "模型没有给出判定，请店长判断")
    async with UnitOfWork() as s:
        # 锁住规则库，和店长同时改单元时按先后来
        if await s.get(RuleKb, kb_id, with_for_update=True) is None:
            raise BuildStop("KB_GONE")
        wrong = {
            x.id: paths.rev(x) for t in tests if grades[t.id][0] == "WRONG" for x in basis[t.id]
        }
        await lessons.save_quiz(s, kb_id, tests, said, grades, wrong)
    counts = Counter(g for g, _ in grades.values())
    return {"quiz": dict(counts)}


# ---------- 测试 ----------


def _answer(c: Checked) -> dict[str, Any]:
    return {
        "reason": c.reason,
        "conclusion": c.conclusion,
        "answer": c.answer,
        "details": [{"label": a, "text": b} for a, b in c.details],
        "cites": list(dict.fromkeys(x.label for x in c.cites)),
    }


def by_rule(kind: str, answers: list[dict[str, Any]]) -> tuple[str, str] | None:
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
    grades = {t.id: by_rule(t.kind, answers[t.id]) for t in tests}
    todo = [t for t in tests if grades[t.id] is None]
    chunks = [todo[i : i + JUDGE_EACH] for i in range(0, len(todo), JUDGE_EACH)]
    replies = await _all(
        [
            meter.tagged(f"judge/{revision}").draft(*judge_prompt(x, answers, index), "results")
            for x in chunks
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


def judge_prompt(
    tests: Sequence[RuleTest | RuleLessonTest],
    answers: dict[uuid.UUID, list[dict[str, Any]]],
    index: KbIndex,
) -> tuple[str, str]:
    """(资料, 任务)。整本规则给整份资料；旧格式只给题目引用的小节。"""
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
        material = (
            f"依据的编号：{'、'.join(t.refs)}"
            if index.whole
            else "原文：\n" + "\n\n".join(x.render() for x in docs)
        )
        out.append(f"第 {n} 题：{t.question}\n{material}\n标准答案：{t.expect}\n{said}")
    asked = "\n\n———\n\n".join(out)
    if index.whole:
        return _saved_material(index), f"{d.JUDGE}\n\n{asked}"
    return d.JUDGE, asked
