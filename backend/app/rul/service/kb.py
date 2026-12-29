"""知识库：导入、发布、列出（RUL-02）。只由命令行调用导入和发布。"""

import asyncio
import uuid

import numpy as np
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.rul.adapters.embedder import TextEmbedder, text_embedder
from app.rul.models import (
    DRAFT,
    PUBLISHED,
    RETIRED,
    WHOLE,
    RuleChunk,
    RuleKb,
    RuleLessonTest,
    RulePatch,
    RuleQuestion,
    RuleSection,
    RuleSynonym,
    RuleTest,
)
from app.rul.schemas import EvalResult, KbFile, RuleGame, RuleGames
from app.rul.service.retrieval import QUESTION_ORDER, split_chunks
from app.rul.service.settings import get_settings
from app.ses import service as ses

STARTERS_MAX = 3


async def _lock_edition(session: AsyncSession, edition_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"rul.kb:{edition_id}"},
    )


def _embed(pieces: list[str]) -> tuple[TextEmbedder | None, np.ndarray | None]:
    embedder = text_embedder()
    return embedder, embedder.documents(pieces) if embedder else None


async def import_kb(session: AsyncSession, data: KbFile, *, actor: Principal) -> RuleKb:
    """校验已在 KbFile 里做完；这里写成 DRAFT 并算好向量。"""
    from app.rul.service import lesson as lessons

    found = await gam.edition_by_code(session, data.edition_code)
    if found is None:
        raise NotFound("RUL_EDITION_NOT_FOUND", f"没有版本编号 {data.edition_code}")
    edition_id, title_id = found
    includes = []
    for x in data.includes:
        ext = await gam.edition_by_code(session, x.edition_code) if x.edition_code else None
        if x.edition_code and ext is None:
            raise NotFound("RUL_EDITION_NOT_FOUND", f"没有版本编号 {x.edition_code}")
        includes.append(
            {
                "key": x.key,
                "name": x.name,
                "edition_id": str(ext[0]) if ext else None,
                "min_players": x.min_players,
                "max_players": x.max_players,
            }
        )
    pieces = [(s.code, c) for s in data.sections for c in split_chunks(s.title, s.text)]
    pieces += [(p.code, c) for p in data.patches for c in split_chunks("", p.text)]
    # 整本规则不检索，不用算向量
    embedder, vectors = (
        (None, None)
        if data.format == WHOLE
        else await asyncio.to_thread(_embed, [c for _, c in pieces])
    )

    await _lock_edition(session, edition_id)
    last = await session.scalar(
        select(func.max(RuleKb.version_no)).where(
            RuleKb.store_id == current_store_id(), RuleKb.edition_id == edition_id
        )
    )
    kb = RuleKb(
        id=new_id(),
        store_id=current_store_id(),
        edition_id=edition_id,
        title_id=title_id,
        name=data.name,
        language=data.language,
        rulebook_version=data.rulebook_version,
        version_no=(last or 0) + 1,
        status=DRAFT,
        format=data.format,
        includes=includes,
        roles=[r.model_dump() for r in data.roles],
        sources=[s.model_dump() for s in data.sources],
        embed_model=embedder.name if embedder else None,
        created_at=clock.now(),
    )
    session.add(kb)
    await session.flush()
    session.add_all(RuleSection(id=new_id(), kb_id=kb.id, **s.model_dump()) for s in data.sections)
    session.add_all(RulePatch(id=new_id(), kb_id=kb.id, **p.model_dump()) for p in data.patches)
    session.add_all(RuleSynonym(id=new_id(), kb_id=kb.id, **s.model_dump()) for s in data.synonyms)
    session.add_all(
        RuleQuestion(id=new_id(), kb_id=kb.id, position=i, **q.model_dump())
        for i, q in enumerate(data.questions)
    )
    session.add_all(lessons.rows(kb.id, data.lesson))
    session.add_all(
        RuleLessonTest(
            id=new_id(),
            kb_id=kb.id,
            position=i,
            when={"players": q.players, "exts": q.exts},
            **q.model_dump(exclude={"players", "exts"}),
        )
        for i, q in enumerate(data.quiz, start=1)
    )
    if vectors is not None:
        session.add_all(
            RuleChunk(id=new_id(), kb_id=kb.id, ref_code=code, text=piece, vec=vec.tolist())
            for (code, piece), vec in zip(pieces, vectors, strict=True)
        )
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.import",
        target_type="rule_kb",
        target_id=str(kb.id),
        after={
            "edition_code": data.edition_code,
            "version_no": kb.version_no,
            "sections": len(data.sections),
            "patches": len(data.patches),
        },
    )
    await session.flush()
    return kb


async def own_draft(session: AsyncSession, kb_id: uuid.UUID) -> RuleKb:
    """锁住一份草稿；已发布、已退役的不能改。"""
    kb = await session.get(RuleKb, kb_id, with_for_update=True)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    if kb.status != DRAFT:
        raise Conflict("RUL_KB_NOT_DRAFT", "已发布的不能直接改，请先复制成新草稿")
    return kb


async def tests_of(session: AsyncSession, kb_id: uuid.UUID) -> list[RuleTest]:
    return list(
        await session.scalars(
            select(RuleTest).where(RuleTest.kb_id == kb_id).order_by(RuleTest.position)
        )
    )


async def refresh_eval(session: AsyncSession, kb: RuleKb, engine: str) -> EvalResult:
    """按每题的判定重算是否达标；店长判过的以店长为准。不改 tested_revision。"""
    from app.rul.service.evaluate import verdict

    worst = {
        str(t.position): (t.kind, t.staff_grade or t.model_grade or "BROKEN")
        for t in await tests_of(session, kb.id)
    }
    result = verdict(worst, engine)
    kb.eval_result = result.model_dump() | {"at": clock.now().isoformat()}
    return result


async def record_eval(session: AsyncSession, kb_id: uuid.UUID, result: EvalResult) -> None:
    kb = await session.get(RuleKb, kb_id)
    if kb is None:
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    kb.eval_result = result.model_dump() | {"at": clock.now().isoformat()}
    kb.tested_revision = kb.revision


async def publish(session: AsyncSession, kb_id: uuid.UUID, *, actor: Principal) -> RuleKb:
    """发布一份草稿，旧版退役。最近一次测试没达标，或测试用的模型不是现在这个，都不能发布。"""
    from app.rul.service import score_sheets
    from app.rul.service.ask import engine_name

    kb = await session.get(RuleKb, kb_id)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    await _lock_edition(session, kb.edition_id)
    await session.refresh(kb)
    if kb.status != DRAFT:
        raise Conflict("RUL_KB_NOT_DRAFT", "只有草稿可以发布")
    if await session.scalar(
        select(func.count()).where(RuleSection.kb_id == kb.id, RuleSection.origin.is_(None))
    ):
        raise Conflict("RUL_KB_ORIGIN", "还有段落没有标明来历")
    result = kb.eval_result or {}
    if (
        not result.get("passed")
        or result.get("engine") != engine_name(kb.format)
        or kb.tested_revision != kb.revision
    ):
        raise Conflict("RUL_KB_NOT_TESTED", "没有用当前模型和提示词通过发布前测试")
    old = await session.scalar(
        select(RuleKb).where(
            RuleKb.store_id == kb.store_id,
            RuleKb.edition_id == kb.edition_id,
            RuleKb.status == PUBLISHED,
        )
    )
    if old is not None:
        old.status = RETIRED
        await session.flush()  # 先退役再发布，满足部分唯一索引
    kb.status = PUBLISHED
    kb.published_at = clock.now()
    await score_sheets.recheck(session, kb, actor=actor)
    await audit.record(
        session,
        actor=actor,
        action="rul.kb.publish",
        target_type="rule_kb",
        target_id=str(kb.id),
        before={"replaced": str(old.id) if old else None},
        after={"version_no": kb.version_no, "eval": result.get("counts")},
    )
    await session.flush()
    return kb


async def published(session: AsyncSession, edition_id: uuid.UUID) -> RuleKb | None:
    return await session.scalar(
        select(RuleKb).where(
            RuleKb.store_id == current_store_id(),
            RuleKb.edition_id == edition_id,
            RuleKb.status == PUBLISHED,
        )
    )


async def edition_name(session: AsyncSession, edition_id: uuid.UUID) -> str | None:
    """这个版本在用的规则库显示的桌游名；没有规则库时为空（S30）。"""
    kb = await published(session, edition_id)
    return kb.name if kb else None


async def for_title(session: AsyncSession, title_id: uuid.UUID) -> list[tuple[uuid.UUID, bool]]:
    """这款桌游已发布的规则资料：（版本，能不能初次教学）。"""
    from app.rul.service import lesson as lessons

    kbs = list(
        await session.scalars(
            select(RuleKb)
            .where(
                RuleKb.store_id == current_store_id(),
                RuleKb.status == PUBLISHED,
                RuleKb.title_id == title_id,
            )
            .order_by(RuleKb.name, RuleKb.edition_id)
        )
    )
    taught = await lessons.steps_by_kb(session, [k.id for k in kbs])
    return [(k.edition_id, lessons.ready(k, taught.get(k.id, []))) for k in kbs]


async def list_games(
    session: AsyncSession, principal: Principal, table_id: uuid.UUID | None = None
) -> RuleGames:
    """可以问的桌游，这张桌上的排前面。

    桌位：顾客固定是自己所在的桌；店员可以指定（从 S-03 进入时带上）。
    功能关闭，或既不在桌也不是店员时 enabled=False，前端据此不显示入口（AC-12）。
    """
    from app.rul.service import lesson as lessons
    from app.rul.service import score_sheets

    conf = await get_settings(session)
    off = RuleGames(
        enabled=False,
        assistant_name=conf.assistant_name,
        question_max_chars=conf.question_max_chars,
        default_edition_id=None,
        missing=[],
        games=[],
    )
    if not conf.enabled or principal.user_id is None:
        return off
    is_staff = principal.has("rul.ask")
    if not (is_staff and table_id):
        seat = await ses.get_active_seat(session, principal.user_id)
        if seat is None and not is_staff:
            return off
        table_id = seat.table_id if seat else None
    here = (
        {p.edition_id: p.title_name for p in await gam.list_placements(session, table_id=table_id)}
        if table_id
        else {}
    )
    kbs = list(
        await session.scalars(
            select(RuleKb)
            .where(RuleKb.store_id == current_store_id(), RuleKb.status == PUBLISHED)
            .order_by(RuleKb.name)
        )
    )
    starters: dict[uuid.UUID, list[str]] = {}
    for q in await session.scalars(
        select(RuleQuestion)
        .where(RuleQuestion.kb_id.in_([k.id for k in kbs]))
        .order_by(*QUESTION_ORDER)
    ):
        starters.setdefault(q.kb_id, []).append(q.text)
    taught = await lessons.steps_by_kb(session, [k.id for k in kbs])
    sheets = await score_sheets.available(session)
    covers = await gam.title_covers(session, [k.title_id for k in kbs])
    games = [
        RuleGame(
            edition_id=k.edition_id,
            title_id=k.title_id,
            name=k.name,
            cover_url=covers.get(k.title_id),
            rulebook_version=k.rulebook_version,
            at_table=k.edition_id in here,
            starters=starters.get(k.id, [])[:STARTERS_MAX],
            has_lesson=lessons.ready(k, taught.get(k.id, [])),
            has_sheet=k.edition_id in sheets,
        )
        for k in kbs
    ]
    games.sort(key=lambda g: not g.at_table)
    mine = [g.edition_id for g in games if g.at_table]
    # 规则里已经包含的扩展，不算缺资料
    known = set(mine) | {
        uuid.UUID(x["edition_id"])
        for k in kbs
        if k.edition_id in here
        for x in k.includes
        if x["edition_id"]
    }
    return RuleGames(
        enabled=True,
        assistant_name=conf.assistant_name,
        question_max_chars=conf.question_max_chars,
        # 桌上常有扩展（没有单独资料），所以只看有资料的；有两款以上才让人选
        default_edition_id=mine[0] if len(mine) == 1 else None,
        missing=sorted({name for e, name in here.items() if e not in known}),
        games=games,
    )
