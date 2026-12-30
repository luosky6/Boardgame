"""教学讲解（S24b、S31，RUL-04）：按本桌情况给目录，一次取一个单元；店长维护单元和角色。

讲解不参与问答，改它不作废发布前测试，已发布的规则库也能改。取讲解不调用模型。
审计只写编号、种类和数量，不写原文；统计只记次数，不记是谁。
"""

import uuid
from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.rul.layout import prose
from app.rul.models import (
    RETIRED,
    RuleKb,
    RuleLessonStat,
    RuleLessonStep,
    RuleLessonTest,
    RulePatch,
    RuleSection,
)
from app.rul.schemas import (
    STEPS_MAX,
    LessonAt,
    LessonCheckOut,
    LessonCheckRow,
    LessonEdit,
    LessonExt,
    LessonFile,
    LessonLink,
    LessonOrder,
    LessonPathIn,
    LessonPathOut,
    LessonPreview,
    LessonRole,
    LessonStatRow,
    LessonTestOut,
    LessonUnitOut,
    LessonUnitRow,
    RoleFile,
    RolesEdit,
    check_lesson,
)
from app.rul.service import art
from app.rul.service import kb as kbs
from app.rul.service import lesson_path as paths
from app.rul.service.lesson_path import Situation
from app.rul.service.retrieval import USABLE_PATCH, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import squash
from app.ses import service as ses
from app.str import service as str_service

CHANGED, TEST = paths.CHANGED, paths.TEST
STAT_DAYS = 30


async def steps_by_kb(
    session: AsyncSession, kb_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[RuleLessonStep]]:
    out: dict[uuid.UUID, list[RuleLessonStep]] = defaultdict(list)
    for x in await session.scalars(
        select(RuleLessonStep)
        .where(RuleLessonStep.kb_id.in_(kb_ids))
        .order_by(RuleLessonStep.position)
    ):
        out[x.kb_id].append(x)
    return out


async def steps_of(session: AsyncSession, kb_id: uuid.UUID) -> list[RuleLessonStep]:
    return (await steps_by_kb(session, [kb_id])).get(kb_id, [])


def ext_keys(kb: RuleKb) -> list[str]:
    return [x["key"] for x in kb.includes]


def ready(kb: RuleKb, steps: list[RuleLessonStep]) -> bool:
    """至少有一种人数和扩展能学。具体到某一桌能不能学，取目录时再看。"""
    return paths.any_ready(steps, ext_keys(kb))


# ---------- 本桌情况 ----------


async def enter(
    session: AsyncSession, principal: Principal, table_id: uuid.UUID | None = None
) -> uuid.UUID | None:
    """谁能看和规则问答一样：在桌顾客，或有 rul.ask 的店员。返回桌位（店员可以没有）。"""
    if not (await get_settings(session)).enabled:
        raise Forbidden("RUL_DISABLED", "桌游助手没有开启")
    if principal.has("rul.ask"):
        return table_id
    seat = await ses.get_active_seat(session, principal.user_id) if principal.user_id else None
    if seat is None:
        raise Forbidden("RUL_NOT_SEATED", "入桌后才能使用桌游助手")
    return seat.table_id


async def published(session: AsyncSession, edition_id: uuid.UUID) -> RuleKb:
    kb = await kbs.published(session, edition_id)
    if kb is None:
        raise NotFound("RUL_NO_LESSON", "这款桌游的讲解暂时不能用")
    return kb


async def _placed(session: AsyncSession, kb: RuleKb, table_id: uuid.UUID | None) -> dict[str, str]:
    if table_id is None:
        return {}
    found = await gam.expansions_on_table(session, table_id, kb.title_id)
    return {str(k): name for k, name in found.items()}


def roles_of(kb: RuleKb, exts: frozenset[str]) -> list[RoleFile]:
    return [r for r in map(RoleFile.model_validate, kb.roles) if r.ext is None or r.ext in exts]


async def situation(
    session: AsyncSession,
    kb: RuleKb,
    table_id: uuid.UUID | None,
    at: LessonAt | None,
    *,
    staff: bool,
    placed: dict[str, str] | None = None,
) -> Situation | None:
    """本桌情况：玩家改过的为准，没给的按这张桌的登记。人数不知道时为空。"""
    players = at.players if at else None
    if players is None and table_id is not None:
        players = (await ses.people_at_tables(session)).get(table_id)
    if players is None:
        return None
    if at is not None and at.exts is not None:
        exts = frozenset(at.exts) & frozenset(ext_keys(kb))
    else:
        if placed is None:
            placed = await _placed(session, kb, table_id)
        exts = frozenset(x["key"] for x in kb.includes if x["edition_id"] in placed)
    codes = {r.code for r in roles_of(kb, exts)}
    if at is not None and at.role in codes:
        codes = {at.role}
    elif not staff:
        codes = set()  # 顾客还没定角色；店员可以看全部
    return Situation(players, exts, frozenset(codes))


# ---------- 目录和单元 ----------


async def path(
    session: AsyncSession, edition_id: uuid.UUID, data: LessonPathIn, *, principal: Principal
) -> LessonPathOut:
    table_id = await enter(session, principal, data.table_id)
    kb = await published(session, edition_id)
    steps = await steps_of(session, kb.id)
    placed = await _placed(session, kb, table_id)
    staff = principal.has("rul.ask")
    at = await situation(session, kb, table_id, data, staff=staff, placed=placed)
    exts = at.exts if at else frozenset(data.exts or ())
    if at is None and data.exts is None:
        exts = frozenset(x["key"] for x in kb.includes if x["edition_id"] in placed)
    seats = await players_of(session, kb, exts)
    most = await players_of(session, kb, frozenset(ext_keys(kb)))
    known = {x["edition_id"] for x in kb.includes}
    out = LessonPathOut(
        ready=False,
        players=at.players if at else None,
        counts=sorted(seats.counts),
        best_players=[n for n in seats.best if n in seats.counts],
        max_with_exts=max(most.counts, default=0),
        solo=1 in seats.counts and paths.route(steps, Situation(1, exts)).ready,
        exts=[LessonExt(key=x["key"], name=x["name"], on=x["key"] in exts) for x in kb.includes],
        missing_exts=sorted({name for e, name in placed.items() if e not in known}),
        roles=[
            LessonRole(code=r.code, name=r.name, trait=r.trait, level=r.level)
            for r in roles_of(kb, exts)
        ],
        units=[],
    )
    if at is None:
        out.ready = ready(kb, steps)  # 选了人数再看
        return out
    if at.players not in seats.counts or not paths.route(steps, at).ready:
        return out
    out.ready = True
    out.units = [
        LessonUnitRow(
            id=x.id,
            stage=x.stage,  # type: ignore[arg-type]
            kind=x.kind,  # type: ignore[arg-type]
            title=x.title,
            trigger=x.trigger,
            roles=x.when.get("roles") or [],
            has_example=x.example is not None,
            available=paths.confirmed(x),
            rev=(now := paths.rev(x)),
            changed=x.id in data.seen and data.seen[x.id] != now,
        )
        for x in paths.choose(steps, at)
    ]
    return out


async def players_of(session: AsyncSession, kb: RuleKb, exts: frozenset[str]) -> gam.PlayerCounts:
    """这款桌游加上这些扩展支持的人数；没登记时不限。最佳人数以基础版为准。

    扩展在店里登记过的以登记为准，没登记的用规则库里写的。
    """
    used = [x for x in kb.includes if x["key"] in exts]
    ids = [kb.edition_id] + [uuid.UUID(x["edition_id"]) for x in used if x["edition_id"]]
    found = await gam.player_counts(session, ids)
    everyone = frozenset(range(1, paths.PLAYERS_MAX + 1))
    base = found.get(kb.edition_id) or gam.PlayerCounts(everyone)
    counts = base.counts
    for x in used:
        known = found.get(uuid.UUID(x["edition_id"])) if x["edition_id"] else None
        if known:
            counts |= known.counts
        elif x.get("min_players") and x.get("max_players"):
            counts |= frozenset(range(x["min_players"], x["max_players"] + 1))
    return gam.PlayerCounts(counts & everyone, base.best)


async def unit(
    session: AsyncSession,
    edition_id: uuid.UUID,
    unit_id: uuid.UUID,
    data: LessonPathIn,
    *,
    principal: Principal,
) -> LessonUnitOut:
    """一个单元的正文。条件、确认状态都在这里重新检查，不信客户端的目录。"""
    kb, x = await _usable(session, edition_id, unit_id, data, principal)
    docs = (await load_index(session, kb)).docs
    labels: dict[str, str] = {}
    for c in x.refs:
        if c in docs:
            labels.setdefault(squash(docs[c].label), docs[c].label)
    await count(session, x.id, "seen")
    return LessonUnitOut(
        id=x.id,
        stage=x.stage,  # type: ignore[arg-type]
        kind=x.kind,  # type: ignore[arg-type]
        title=x.title,
        text=x.text,
        example=x.example,
        cites=list(labels.values()),
        rev=paths.rev(x),
        art=await art.listed(session, kb, texts=(x.text, x.example or "")),
    )


async def _usable(
    session: AsyncSession,
    edition_id: uuid.UUID,
    unit_id: uuid.UUID,
    data: LessonPathIn,
    principal: Principal,
) -> tuple[RuleKb, RuleLessonStep]:
    table_id = await enter(session, principal, data.table_id)
    kb = await published(session, edition_id)
    steps = await steps_of(session, kb.id)
    at = await situation(session, kb, table_id, data, staff=principal.has("rul.ask"))
    seats = await players_of(session, kb, at.exts if at else frozenset())
    if at is not None and at.players in seats.counts and paths.route(steps, at).ready:
        for x in paths.choose(steps, at):
            if x.id == unit_id and paths.confirmed(x):
                return kb, x
    raise NotFound("RUL_NO_LESSON", "这部分讲解暂时不能用")


async def record(
    session: AsyncSession,
    edition_id: uuid.UUID,
    unit_id: uuid.UUID,
    data: LessonPathIn,
    event: str,
    *,
    principal: Principal,
) -> None:
    _, x = await _usable(session, edition_id, unit_id, data, principal)
    await count(session, x.id, event.lower())


async def count(session: AsyncSession, step_id: uuid.UUID, what: str) -> None:
    col = getattr(RuleLessonStat, what)
    await session.execute(
        insert(RuleLessonStat)
        .values(step_id=step_id, business_day=await str_service.business_day(session), **{what: 1})
        .on_conflict_do_update(
            index_elements=[RuleLessonStat.step_id, RuleLessonStat.business_day],
            set_={what: col + 1},
        )
    )


# ---------- 和问答的联系 ----------


async def watching(
    session: AsyncSession, kb: RuleKb, unit_id: uuid.UUID | None, at: Situation | None
) -> RuleLessonStep | None:
    """提问时正在看的单元。已经改成待确认、删掉或不适合本桌的不带，照常回答问题。"""
    if unit_id is None or at is None:
        return None
    x = await session.get(RuleLessonStep, unit_id)
    if x is None or x.kb_id != kb.id or not paths.confirmed(x) or not paths.fits(x, at):
        return None
    return x


def context(x: RuleLessonStep) -> str:
    """放在问题前面，不放进规则包，规则包的缓存不受影响。"""
    text = prose(x.text, captions=True)
    example = f"\n例子：{prose(x.example, captions=True)}" if x.example else ""
    return (
        "玩家正在看下面这段讲解，问的“这句”“这一步”多半指它。讲解只是背景，不是规则依据，"
        "cites 不能引用它；和规则资料不一致时，以规则资料为准并指出来。\n"
        f"讲解《{x.title}》（根据 {'、'.join(x.refs)}）：{text}{example}\n\n"
    )


async def explain(
    session: AsyncSession,
    kb_id: uuid.UUID,
    at: Situation | None,
    cited: list[str],
    skip: uuid.UUID | None,
) -> LessonLink | None:
    """ "看这一步的讲解"：由程序按引用的编号匹配，不调用模型。"""
    if at is None or not cited:
        return None
    x = paths.explain(await steps_of(session, kb_id), at, cited, skip)
    return LessonLink(id=x.id, title=x.title) if x else None


# ---------- 维护 ----------


async def own(session: AsyncSession, kb_id: uuid.UUID) -> RuleKb:
    """锁住规则库；草稿和已发布的都能改讲解。"""
    kb = await session.get(RuleKb, kb_id, with_for_update=True)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    if kb.status == RETIRED:
        raise Conflict("RUL_KB_RETIRED", "已退役的规则库不能改讲解")
    kbs.check_format(kb)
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
    """改一个单元或新增（step_id 为空，排在最后）；保存即店长确认。"""
    kb = await own(session, kb_id)
    if bad := sorted(set(data.refs) - await usable_refs(session, kb.id)):
        raise AppError("RUL_KB_REF", f"没有这些编号：{'、'.join(bad)}", status_code=422)
    _valid([data], kb)
    if step_id is None:
        total, last = (
            await session.execute(
                select(func.count(), func.max(RuleLessonStep.position)).where(
                    RuleLessonStep.kb_id == kb.id
                )
            )
        ).one()
        if total >= STEPS_MAX:
            raise Conflict("RUL_LESSON_MAX", f"讲解最多 {STEPS_MAX} 个单元")
        row = RuleLessonStep(id=new_id(), kb_id=kb.id, position=(last or 0) + 1)
        session.add(row)
    else:
        row = await _step(session, kb, step_id)
    for k, v in data.model_dump().items():
        setattr(row, k, v)
    row.note, row.confirmed_at = None, clock.now()
    await _log(session, kb, actor, "save", step=str(row.id), kind=row.kind)


def _valid(steps: list[LessonEdit], kb: RuleKb) -> None:
    try:
        check_lesson(steps, [RoleFile.model_validate(r) for r in kb.roles], set(ext_keys(kb)))
    except ValueError as e:
        raise AppError("RUL_LESSON_INVALID", str(e), status_code=422) from e


async def _step(session: AsyncSession, kb: RuleKb, step_id: uuid.UUID) -> RuleLessonStep:
    row = await session.get(RuleLessonStep, step_id)
    if row is None or row.kb_id != kb.id:
        raise NotFound("RUL_LESSON_NOT_FOUND", "没有这个讲解单元")
    return row


async def drop(
    session: AsyncSession, kb_id: uuid.UUID, step_id: uuid.UUID, *, actor: Principal
) -> None:
    kb = await own(session, kb_id)
    row = await _step(session, kb, step_id)
    await session.delete(row)
    await _log(session, kb, actor, "delete", step=str(row.id), kind=row.kind)


async def put_order(
    session: AsyncSession, kb_id: uuid.UUID, data: LessonOrder, *, actor: Principal
) -> None:
    """换顺序：不算改动，不用重新确认，也不提示顾客。"""
    kb = await own(session, kb_id)
    steps = {x.id: x for x in await steps_of(session, kb.id)}
    if len(data.ids) != len(steps) or set(data.ids) != set(steps):
        raise Conflict("RUL_LESSON_ORDER", "讲解单元已经变过，请刷新后再排")
    for sign in (-1, 1):  # 唯一约束逐行检查，先改成负数再翻回来
        for i, x in enumerate(data.ids, start=1):
            steps[x].position = sign * i
        await session.flush()
    await _log(session, kb, actor, "order", steps=len(steps))


async def put_roles(
    session: AsyncSession, kb_id: uuid.UUID, data: RolesEdit, *, actor: Principal
) -> None:
    kb = await own(session, kb_id)
    codes = {r.code for r in data.roles}
    for x in await steps_of(session, kb.id):
        if gone := sorted(set(x.when.get("roles") or ()) - codes):
            raise Conflict(
                "RUL_ROLE_USED", f"「{x.title}」还在用角色 {'、'.join(gone)}，请先改这个单元"
            )
    try:
        check_lesson([], data.roles, set(ext_keys(kb)))
    except ValueError as e:
        raise AppError("RUL_LESSON_INVALID", str(e), status_code=422) from e
    kb.roles = [r.model_dump() for r in data.roles]
    await _log(session, kb, actor, "roles", roles=len(data.roles))


async def preview(session: AsyncSession, kb_id: uuid.UUID, data: LessonAt) -> LessonPreview:
    kb = await session.get(RuleKb, kb_id)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    at = await situation(session, kb, None, data, staff=False)
    if at is None:
        raise AppError("RUL_LESSON_INVALID", "请先选人数", status_code=422)
    steps = await steps_of(session, kb.id)
    return LessonPreview(
        ready=paths.route(steps, at).ready, ids=[x.id for x in paths.choose(steps, at)]
    )


async def check(session: AsyncSession, kb_id: uuid.UUID) -> LessonCheckOut:
    """各种人数和扩展的缺项、没有讲解的角色、最近的使用次数和学完测试。"""
    kb = await session.get(RuleKb, kb_id)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    steps = await steps_of(session, kb.id)
    names = {x["key"]: x["name"] for x in kb.includes}
    found = []
    for exts in paths.combos(list(names)):
        seats = await players_of(session, kb, exts)
        found += paths.check(steps, exts, sorted(seats.counts))
    done = {
        r
        for x in steps
        if x.stage == paths.ROLE and paths.confirmed(x)
        for r in x.when.get("roles") or ()
    }
    since = await str_service.business_day(session) - timedelta(days=STAT_DAYS - 1)
    t = RuleLessonStat
    stats = await session.execute(
        select(
            t.step_id, func.sum(t.seen), func.sum(t.example), func.sum(t.asked), func.sum(t.staff)
        )
        .where(t.step_id.in_([x.id for x in steps]), t.business_day >= since)
        .group_by(t.step_id)
    )
    tests = await quiz_of(session, kb.id)
    return LessonCheckOut(
        rows=[
            LessonCheckRow(
                players=c.players,
                exts=[names[k] for k in names if k in c.exts],
                units=c.route.units,
                chars=c.route.chars,
                ready=c.route.ready,
                issues=list(c.issues),
            )
            for c in found
        ],
        roles_waiting=[r["name"] for r in kb.roles if r["code"] not in done],
        stats=[LessonStatRow(id=i, seen=a, example=b, asked=c, staff=d) for i, a, b, c, d in stats],
        tests=[LessonTestOut.model_validate(x, from_attributes=True) for x in tests],
    )


def rows(kb_id: uuid.UUID, steps: list[LessonFile]) -> list[RuleLessonStep]:
    return [
        RuleLessonStep(id=new_id(), kb_id=kb_id, position=i, **x.model_dump())
        for i, x in enumerate(steps, start=1)
    ]


async def replace(
    session: AsyncSession,
    kb_id: uuid.UUID,
    steps: list[LessonFile],
    roles: list[RoleFile],
    *,
    actor: Principal,
) -> int:
    """换成新起草的讲解和角色，全部待确认。起草期间被删掉的依据去掉。"""
    kb = await own(session, kb_id)
    known = await usable_refs(session, kb.id)
    kept = []
    for x in steps:
        if refs := [c for c in x.refs if c in known]:
            kept.append(x.model_copy(update={"refs": refs}))
    if not kept:
        return 0
    kb.roles = [x.model_dump() for x in roles]
    _valid([*kept], kb)
    await session.execute(delete(RuleLessonStep).where(RuleLessonStep.kb_id == kb.id))
    session.add_all(rows(kb.id, kept))
    await _log(session, kb, actor, "draft", steps=len(kept))
    return len(kept)


async def stale(
    session: AsyncSession, kb_id: uuid.UUID, code: str, instead: list[str] | None = None
) -> None:
    """依据改了：引用它的单元退回待确认。instead 不为空表示这个编号被删，没有别的依据时改用它们。"""
    for x in await steps_of(session, kb_id):
        if code not in x.refs:
            continue
        if instead is not None:
            x.refs = [c for c in x.refs if c != code] or instead
        x.confirmed_at, x.note = None, CHANGED
    await session.flush()


# ---------- 学完会不会 ----------


async def quiz_of(session: AsyncSession, kb_id: uuid.UUID) -> list[RuleLessonTest]:
    found = await session.scalars(
        select(RuleLessonTest)
        .where(RuleLessonTest.kb_id == kb_id)
        .order_by(RuleLessonTest.position)
    )
    return list(found)


async def save_quiz(
    session: AsyncSession,
    kb_id: uuid.UUID,
    tests: list[RuleLessonTest],
    answers: dict[uuid.UUID, str | None],
    grades: dict[uuid.UUID, tuple[str, str]],
    wrong: dict[uuid.UUID, str],
) -> None:
    """记下结果；wrong 是答错的题用到的单元和当时的标识，退回待确认。测试期间改过的不动。"""
    saved = {x.id: x for x in await quiz_of(session, kb_id)}
    for t in tests:
        row = saved.get(t.id) or t
        if row is t:
            session.add(t)
        row.answer = answers[t.id]
        row.grade, row.note = grades[t.id][0], grades[t.id][1][:300]
    for x in await steps_of(session, kb_id):
        if wrong.get(x.id) == paths.rev(x):
            x.confirmed_at, x.note = None, TEST
    await session.flush()
