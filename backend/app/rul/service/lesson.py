"""教学讲稿（S24b，RUL-04）：顾客一段一段地取，店长逐段确认。

讲稿不参与问答，改它不作废发布前测试，已发布的规则库也能改。取讲稿不调用模型。
审计只写编号、种类和数量，不写原文。
"""

import hashlib
import json
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit
from app.rul.models import RETIRED, RuleKb, RuleLessonStep, RulePatch, RuleSection
from app.rul.schemas import LessonEdit, LessonFile, LessonOut
from app.rul.service import kb as kbs
from app.rul.service.retrieval import USABLE_PATCH, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import squash
from app.ses import service as ses

ORDER = ("GOAL", "SETUP", "TURN", "ACTION", "END", "PITFALL")
REQUIRED = ("GOAL", "SETUP", "TURN", "END")
STEPS_MAX = 15
CHANGED = "CHANGED"


def _sorted(steps: list[RuleLessonStep]) -> list[RuleLessonStep]:
    return sorted(steps, key=lambda x: (ORDER.index(x.kind), x.position))


async def steps_by_kb(
    session: AsyncSession, kb_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[RuleLessonStep]]:
    out: dict[uuid.UUID, list[RuleLessonStep]] = defaultdict(list)
    for x in await session.scalars(select(RuleLessonStep).where(RuleLessonStep.kb_id.in_(kb_ids))):
        out[x.kb_id].append(x)
    return {k: _sorted(v) for k, v in out.items()}


async def steps_of(session: AsyncSession, kb_id: uuid.UUID) -> list[RuleLessonStep]:
    return (await steps_by_kb(session, [kb_id])).get(kb_id, [])


def missing(steps: list[RuleLessonStep]) -> list[str]:
    have = {x.kind for x in steps}
    return [k for k in REQUIRED if k not in have]


def ready(steps: list[RuleLessonStep]) -> bool:
    """有一段没确认就整份不用，免得顾客学到一半缺一截。"""
    return not missing(steps) and all(x.confirmed_at is not None for x in steps)


# ---------- 取一段 ----------


def _rev(steps: list[RuleLessonStep]) -> str:
    body = json.dumps([[str(x.id), x.kind, x.title, x.text] for x in steps], ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


async def read(
    session: AsyncSession,
    edition_id: uuid.UUID,
    step: int,
    rev: str | None,
    *,
    principal: Principal,
) -> LessonOut:
    """谁能看和规则问答一样：在桌顾客，或有 rul.ask 的店员。"""
    if not (await get_settings(session)).enabled:
        raise Forbidden("RUL_DISABLED", "桌游助手没有开启")
    if not principal.has("rul.ask") and (
        principal.user_id is None or await ses.get_active_seat(session, principal.user_id) is None
    ):
        raise Forbidden("RUL_NOT_SEATED", "入桌后才能使用桌游助手")
    kb = await kbs.published(session, edition_id)
    steps = await steps_of(session, kb.id) if kb else []
    if kb is None or not ready(steps):
        raise NotFound("RUL_NO_LESSON", "这份讲稿暂时不能用")
    now = _rev(steps)
    restarted = rev is not None and rev != now
    n = 1 if restarted else step
    if n > len(steps):
        raise NotFound("RUL_NO_LESSON", "这份讲稿暂时不能用")
    x = steps[n - 1]
    docs = (await load_index(session, kb)).docs
    labels: dict[str, str] = {}
    for c in x.refs:
        if c in docs:
            labels.setdefault(squash(docs[c].label), docs[c].label)
    return LessonOut(
        rev=now,
        restarted=restarted,
        step=n,
        total=len(steps),
        kind=x.kind,  # type: ignore[arg-type]
        title=x.title,
        text=x.text,
        cites=list(labels.values()),
    )


# ---------- 维护 ----------


async def own(session: AsyncSession, kb_id: uuid.UUID) -> RuleKb:
    """锁住规则库；草稿和已发布的都能改讲稿。"""
    kb = await session.get(RuleKb, kb_id, with_for_update=True)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    if kb.status == RETIRED:
        raise Conflict("RUL_KB_RETIRED", "已退役的规则库不能改讲稿")
    return kb


async def usable_refs(session: AsyncSession, kb_id: uuid.UUID) -> set[str]:
    out = set(await session.scalars(select(RuleSection.code).where(RuleSection.kb_id == kb_id)))
    return out | set(
        await session.scalars(
            select(RulePatch.code).where(
                RulePatch.kb_id == kb_id, RulePatch.status.in_(USABLE_PATCH)
            )
        )
    )


async def _log(
    session: AsyncSession, kb: RuleKb, actor: Principal, action: str, **what: Any
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=f"rul.lesson.{action}",
        target_type="rule_kb",
        target_id=str(kb.id),
        after=what,
    )
    await session.flush()


async def save(
    session: AsyncSession,
    kb_id: uuid.UUID,
    step_id: uuid.UUID | None,
    data: LessonEdit,
    *,
    actor: Principal,
) -> None:
    """改一段或新增（step_id 为空）；保存即店长确认。"""
    kb = await own(session, kb_id)
    if bad := sorted(set(data.refs) - await usable_refs(session, kb.id)):
        raise AppError("RUL_KB_REF", f"没有这些编号：{'、'.join(bad)}", status_code=422)
    if step_id is None:
        count, last = (
            await session.execute(
                select(func.count(), func.max(RuleLessonStep.position)).where(
                    RuleLessonStep.kb_id == kb.id
                )
            )
        ).one()
        if count >= STEPS_MAX:
            raise Conflict("RUL_LESSON_MAX", f"讲稿最多 {STEPS_MAX} 段")
        row = RuleLessonStep(id=new_id(), kb_id=kb.id, position=(last or 0) + 1)
        session.add(row)
    else:
        row = await _step(session, kb, step_id)
    for k, v in data.model_dump().items():
        setattr(row, k, v)
    row.note, row.confirmed_at = None, clock.now()
    await _log(session, kb, actor, "save", step=str(row.id), kind=row.kind)


async def _step(session: AsyncSession, kb: RuleKb, step_id: uuid.UUID) -> RuleLessonStep:
    row = await session.get(RuleLessonStep, step_id)
    if row is None or row.kb_id != kb.id:
        raise NotFound("RUL_LESSON_NOT_FOUND", "没有这一段讲稿")
    return row


async def drop(
    session: AsyncSession, kb_id: uuid.UUID, step_id: uuid.UUID, *, actor: Principal
) -> None:
    kb = await own(session, kb_id)
    row = await _step(session, kb, step_id)
    await session.delete(row)
    await _log(session, kb, actor, "delete", step=str(row.id), kind=row.kind)


def rows(kb_id: uuid.UUID, steps: list[LessonFile]) -> list[RuleLessonStep]:
    return [
        RuleLessonStep(id=new_id(), kb_id=kb_id, position=i, **x.model_dump())
        for i, x in enumerate(steps, start=1)
    ]


async def replace(
    session: AsyncSession, kb_id: uuid.UUID, steps: list[LessonFile], *, actor: Principal
) -> int:
    """换成新起草的讲稿，全部待确认。起草期间被删掉的依据去掉。"""
    kb = await own(session, kb_id)
    known = await usable_refs(session, kb.id)
    kept = []
    for x in steps:
        if refs := [c for c in x.refs if c in known]:
            kept.append(x.model_copy(update={"refs": refs}))
    if not kept:
        return 0
    await session.execute(delete(RuleLessonStep).where(RuleLessonStep.kb_id == kb.id))
    session.add_all(rows(kb.id, kept))
    await _log(session, kb, actor, "draft", steps=len(kept))
    return len(kept)


async def stale(
    session: AsyncSession, kb_id: uuid.UUID, code: str, instead: list[str] | None = None
) -> None:
    """依据改了：引用它的段落退回待确认。instead 不为空表示这个编号被删，没有别的依据时改用它们。"""
    for x in await steps_of(session, kb_id):
        if code not in x.refs:
            continue
        if instead is not None:
            x.refs = [c for c in x.refs if c != code] or instead
        x.confirmed_at, x.note = None, CHANGED
    await session.flush()
