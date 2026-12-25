"""提问（S24a spec §4，plan §4）。

三步：短事务里检查并预留费用 → 不占数据库连接地检索和调用模型 → 短事务里保存并结算。
旧格式的规则库最多调用两次模型：先用检索到的小节，没有得到答案再用整本规则。
新格式（S29）整本规则直接回答，见 whole.py。
"""

import asyncio
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import events
from app.plt.service.llm_price import LlmPrice, get_price, max_tokens_in
from app.rul.adapters import embedder as embedders
from app.rul.adapters import llm as llms
from app.rul.models import (
    ANSWERED,
    CHUNK,
    DONE,
    ERROR,
    FAILED,
    NOT_IN_RULES,
    OFF_TOPIC,
    PENDING,
    PUBLISHED,
    TEACH,
    UNCLEAR,
    UNSURE,
    WHOLE,
    QaMessage,
    QaSession,
    RuleKb,
    RuleQuestion,
    RuleSection,
)
from app.rul.schemas import (
    LessonLink,
    RulDay,
    RuleAskIn,
    RuleChatOut,
    RuleDetail,
    RuleEntry,
    RuleFeedbackIn,
    RuleMessageOut,
    RuleNote,
    RuleSegment,
    RulSettings,
    RulStatus,
)
from app.rul.service import kb as kbs
from app.rul.service import lesson as lessons
from app.rul.service import whole
from app.rul.service.answer import (
    PROMPT_VERSION,
    SYSTEM,
    Checked,
    Cite,
    Turn,
    check,
    system_prompt,
    user_prompt,
    wants_teaching,
)
from app.rul.service.budget import BudgetExceeded, ledger
from app.rul.service.lesson_path import Situation
from app.rul.service.retrieval import CONTEXT_MAX_CHARS, KbIndex, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import chinese, display, mark, question_hash, redact, squash
from app.ses import service as ses
from app.str import service as str_service

log = logging.getLogger(__name__)

PENDING_TIMEOUT = timedelta(minutes=5)
STATUS_DAYS = 7  # 后台运行状态显示最近几个营业日

# 固定话术：这些情况不显示模型写的内容（rules-assistant §4）
FIXED = {
    NOT_IN_RULES: "规则书未作说明，可与同桌事先约定，或由店员协助确认。",
    UNCLEAR: "规则书对此没有明确规定，可由店员协助约定。",
    OFF_TOPIC: "这里只解答当前桌游的规则，其他事宜可联系店员。",
    TEACH: "可由店员为全桌讲解。",
    UNSURE: "这个问题两次核对的结果不一样，请店员一起确认。",
    ERROR: "暂时无法回答，请稍后再试，或联系店员。",
}


def engine_name(format: str = CHUNK) -> str:
    version = whole.PROMPT_VERSION if format == WHOLE else PROMPT_VERSION
    return f"{llms.rules_llm().name}/{version}"


# ---------- 费用 ----------


def _max_cost(price: LlmPrice, prompt_tokens: int) -> int:
    return price.hold_micro(prompt_tokens, llms.MAX_OUTPUT_TOKENS)


# ---------- 输出 ----------


def message_out(m: QaMessage) -> RuleMessageOut:
    ticket = None
    if m.result == TEACH:
        ticket = "TEACH"
    elif m.result is not None and m.result != ANSWERED:
        ticket = "RULES"
    # "规则书第10页"和"规则书第 10 页"是同一处，保留先出现的写法
    labels: dict[str, str] = {}
    for c in m.cites:
        labels.setdefault(squash(c["label"]), c["label"])
    return RuleMessageOut(
        id=m.id,
        session_id=m.session_id,
        question=m.question,
        result=m.result,  # type: ignore[arg-type]
        conclusion=m.conclusion or "",
        answer=m.answer or "",
        details=[RuleDetail(**d) for d in m.details],
        related=m.related,
        cites=list(labels.values()),
        inferred=m.inferred,
        suggest_ticket=ticket,  # type: ignore[arg-type]
        explain=LessonLink(**m.explain) if m.explain else None,
        helpful=m.helpful,
        feedback_reason=m.feedback_reason,  # type: ignore[arg-type]
        created_at=m.created_at,
    )


# ---------- 第一步：检查和预留 ----------


@dataclass(frozen=True)
class _Job:
    message_id: uuid.UUID
    settings: RulSettings
    price: LlmPrice
    index: KbIndex
    question: str
    history: tuple[Turn, ...]
    table: whole.Table | None = None  # 桌上在用的扩展，只有新格式才查
    at: Situation | None = None  # 本桌情况，用来找"这一步的讲解"（S31）
    lead: str = ""  # 正在看的讲解单元
    book_tokens: int | None = None  # 规则包的实际长度（S34），没有记录时为空


async def _history(session: AsyncSession, session_id: uuid.UUID, turns: int) -> tuple[Turn, ...]:
    if turns == 0:
        return ()
    rows = await session.scalars(
        select(QaMessage)
        .where(QaMessage.session_id == session_id, QaMessage.status == DONE)
        .order_by(QaMessage.created_at.desc(), QaMessage.id.desc())
        .limit(turns)
    )
    return tuple(
        Turn(
            m.question,
            "。".join(x for x in (m.conclusion, m.answer) if x),
            tuple(c["code"] for c in m.cites),
        )
        for m in reversed(list(rows))
    )


async def _rejected(session: AsyncSession, kb_id: uuid.UUID, digest: str) -> bool:
    return bool(
        await session.scalar(
            select(
                exists().where(
                    QaMessage.kb_id == kb_id,
                    QaMessage.question_hash == digest,
                    QaMessage.helpful.is_(False),
                )
            )
        )
    )


async def rejected(session: AsyncSession, kb_id: uuid.UUID, question: str) -> bool:
    """有人反馈过"答得不对"的问题，再答也不会被复用，不用预先答（S34）。"""
    return await _rejected(session, kb_id, question_hash(redact(question)))


async def _reusable(
    session: AsyncSession, kb: RuleKb, digest: str, exts: list[str]
) -> QaMessage | None:
    """同一知识库、同一模型、桌上扩展也相同时，文字完全相同的问题。有人反馈"答得不对"之后不再复用。"""
    same = (QaMessage.kb_id == kb.id, QaMessage.question_hash == digest)
    if await _rejected(session, kb.id, digest):
        return None
    return await session.scalar(
        select(QaMessage)
        .where(
            *same,
            QaMessage.engine == engine_name(kb.format),
            QaMessage.status == DONE,
            QaMessage.result == ANSWERED,
            QaMessage.follow_up.is_(False),
            QaMessage.exts == exts,
        )
        .order_by(QaMessage.created_at.desc())
        .limit(1)
    )


async def _is_common(session: AsyncSession, kb: RuleKb, digest: str) -> bool:
    """是不是这份规则库的常问问题。它们单独就能看懂，不需要之前的对话（S34）。"""
    texts = await session.scalars(select(RuleQuestion.text).where(RuleQuestion.kb_id == kb.id))
    return any(question_hash(redact(x)) == digest for x in texts)


async def book_tokens(session: AsyncSession, kb_id: uuid.UUID) -> int | None:
    """最近一次成功提问实际读了多少 token；核对过的读了两遍，取一半（S34）。

    里面还含当时的问题和对话，所以只会比规则包本身略长。
    """
    m = await session.scalar(
        select(QaMessage)
        .where(
            QaMessage.kb_id == kb_id,
            QaMessage.engine == engine_name(WHOLE),
            QaMessage.status == DONE,
            QaMessage.tokens_in.is_not(None),
            QaMessage.review.is_distinct_from(whole.BROKEN),
        )
        .order_by(QaMessage.created_at.desc())
        .limit(1)
    )
    if m is None:
        return None
    total = (m.tokens_in or 0) + (m.tokens_cached or 0)
    return total if m.review is None else -(-total // 2)


def _restore(m: QaMessage) -> Checked:
    return Checked(
        ANSWERED,
        conclusion=m.conclusion or "",
        answer=m.answer or "",
        details=tuple((d["label"], d["text"]) for d in m.details),
        cites=tuple(Cite(c["code"], c["label"], tuple(c["quotes"])) for c in m.cites),
        inferred=m.inferred,
    )


async def _check_limits(
    session: AsyncSession,
    s: RulSettings,
    user_id: uuid.UUID,
    table_id: uuid.UUID | None,
    day: date,
) -> None:
    recent = await session.scalar(
        select(func.count()).where(
            QaMessage.user_id == user_id,
            QaMessage.created_at > clock.now() - timedelta(minutes=10),
        )
    )
    if (recent or 0) >= s.per_user_10min:
        raise AppError("RUL_TOO_MANY", "问得有点快，请过几分钟再问", status_code=429)
    if table_id is None:
        return
    today = await session.scalar(
        select(func.count()).where(QaMessage.table_id == table_id, QaMessage.business_day == day)
    )
    if (today or 0) >= s.per_table_day:
        raise AppError("RUL_TABLE_LIMIT", "这张桌今天的提问次数已用完，请找店员", status_code=429)


async def _prepare(
    session: AsyncSession, data: RuleAskIn, principal: Principal, key: str
) -> _Job | RuleMessageOut:
    s = await get_settings(session)
    if not s.enabled:
        raise Forbidden("RUL_DISABLED", "桌游助手没有开启")
    user_id = principal.user_id
    if user_id is None:
        raise Forbidden("RUL_NOT_SEATED", "入桌后才能使用桌游助手")
    if len(data.question) > s.question_max_chars:
        raise AppError("RUL_QUESTION_TOO_LONG", f"问题不能超过 {s.question_max_chars} 个字")
    question = redact(data.question)
    digest = question_hash(question)
    day = await str_service.business_day(session)

    # 重复提交：先于其他检查，已离桌也能拿到上次的结果
    prior = await session.scalar(
        select(QaMessage).where(QaMessage.user_id == user_id, QaMessage.idempotency_key == key)
    )
    if prior is not None:
        if prior.question_hash != digest:
            raise Conflict("PLT_IDEMPOTENCY_CONFLICT", "同一个幂等键对应了不同的请求内容")
        if prior.status == PENDING:
            raise Conflict("RUL_IN_PROGRESS", "这个问题还在处理")
        return message_out(prior)

    table_id = None
    if not principal.has("rul.ask"):
        seat = await ses.get_active_seat(session, user_id)
        if seat is None:
            raise Forbidden("RUL_NOT_SEATED", "入桌后才能使用桌游助手")
        table_id = seat.table_id
    kb = await kbs.published(session, data.edition_id)
    if kb is None:
        raise NotFound("RUL_NO_KB", "这款桌游还没有规则资料")
    # 要完整教学的不调用模型，本桌次数用完也能问（S24b）
    teach = wants_teaching(question)
    if principal.actor_type != "SYSTEM":  # 预先答题（S34）不限频率，另有费用上限
        await _check_limits(session, s, user_id, None if teach else table_id, day)

    now = clock.now()
    if data.session_id is None:
        chat = QaSession(
            id=new_id(),
            store_id=current_store_id(),
            edition_id=data.edition_id,
            user_id=user_id,
            created_at=now,
        )
        session.add(chat)
        await session.flush()
        history: tuple[Turn, ...] = ()
    else:
        found = await session.get(QaSession, data.session_id)
        if found is None or found.user_id != user_id or found.edition_id != data.edition_id:
            raise NotFound("RUL_SESSION_NOT_FOUND", "没有这次对话")
        chat = found
        history = await _history(session, chat.id, s.history_turns)

    placed: dict[str, str] = {}
    if kb.format == WHOLE and table_id is not None:
        found_exts = await gam.expansions_on_table(session, table_id, kb.title_id)
        placed = {str(k): name for k, name in found_exts.items()}
    exts = sorted(placed)
    at = await lessons.situation(session, kb, table_id, data.lesson, staff=principal.has("rul.ask"))
    viewing = await lessons.watching(session, kb, data.lesson.unit_id if data.lesson else None, at)

    lead = lessons.context(viewing) if viewing else ""
    # 常问问题单独回答：不带对话和讲解，才能互相复用
    if common := await _is_common(session, kb, digest):
        history, lead = (), ""

    msg = QaMessage(
        id=new_id(),
        store_id=current_store_id(),
        session_id=chat.id,
        kb_id=kb.id,
        user_id=user_id,
        table_id=table_id,
        business_day=day,
        idempotency_key=key,
        status=PENDING,
        question=question,
        question_hash=digest,
        engine=engine_name(kb.format),
        follow_up=bool(history) or (viewing is not None and not common),
        unit_id=viewing.id if viewing else None,
        details=[],
        related=[],
        cites=[],
        exts=exts,
        inferred=False,
        fallback=False,
        reused=False,
        reserved_micro=0,
        cost_micro=0,
        created_at=now,
    )
    # 先写提问再预留费用：锁的顺序和收尾（先锁提问、再锁费用汇总）一致，避免死锁；
    # 同一个幂等键并发提交时，后到的在这里撞上唯一约束
    session.add(msg)
    try:
        await session.flush()
    except IntegrityError as e:
        raise Conflict("RUL_IN_PROGRESS", "这个问题还在处理") from e
    if viewing is not None:
        await lessons.count(session, viewing.id, "asked")
    # 不需要调用模型的两种情况：要完整教学、同样的问题刚答过
    if teach:
        await _complete(session, msg, Checked(TEACH))
        return message_out(msg)
    if not msg.follow_up and (old := await _reusable(session, kb, digest, exts)) is not None:
        msg.reused = True
        await _complete(session, msg, _restore(old), related=old.related, at=at)
        return message_out(msg)

    index = await load_index(session, kb)
    price = await get_price(session)
    table = whole.on_table(index, placed) if placed else None
    book = await book_tokens(session, kb.id) if index.whole else None
    if index.whole:
        user = whole.user_prompt(question, history, table, lead)
        reserve = whole.max_cost(price, whole.system_prompt(index), user, book)
    else:
        talk = len(lead + user_prompt(question, history)) + len(SYSTEM)
        # 检索一次加整本一次；每条资料另有编号和出处，多留一些
        reserve = _max_cost(price, talk + CONTEXT_MAX_CHARS + 8000)
        reserve += _max_cost(price, talk + max_tokens_in(index.full_text))
    try:
        await ledger().reserve(session, principal, ref_id=msg.id, amount=reserve, day=day)
    except BudgetExceeded as e:
        raise AppError("RUL_BUDGET", "桌游助手今天的额度用完了，请找店员", status_code=429) from e
    msg.reserved_micro = reserve
    await session.flush()
    return _Job(msg.id, s, price, index, question, history, table, at, lead, book)


# ---------- 第二步：检索和调用模型 ----------


@dataclass
class _Outcome:
    checked: Checked
    cost: int = 0
    fallback: bool = False
    failed: bool = False
    related: list[str] = field(default_factory=list)
    review: str | None = None  # 以下只有新格式才有（S29）
    tokens_in: int | None = None
    tokens_cached: int | None = None


async def _run_whole(job: _Job, model: llms.RulesLlm, *, seconds: float | None) -> _Outcome:
    r = await whole.answer(
        model,
        job.price,
        job.index,
        job.question,
        job.history,
        job.table,
        lead=job.lead,
        seconds=seconds,
        known=job.book_tokens,
    )
    out = _Outcome(
        r.checked,
        cost=r.cost,
        failed=r.failed,
        review=r.review,
        tokens_in=r.tokens_in,
        tokens_cached=r.tokens_cached,
    )
    if not r.failed and r.checked.reason != OFF_TOPIC:
        out.related = job.index.related(
            [c.code for c in r.checked.cites],
            [],
            [*(t.question for t in job.history), job.question],
            [c for t in job.history for c in t.cites],
        )
    return out


async def _run(
    job: _Job, model: llms.RulesLlm | None = None, *, seconds: float | None = whole.TOTAL_SECONDS
) -> _Outcome:
    if job.index.whole:
        return await _run_whole(job, model or llms.rules_llm(), seconds=seconds)
    s, index, out = job.settings, job.index, _Outcome(Checked(NOT_IN_RULES))
    model = model or llms.rules_llm()
    user = job.lead + user_prompt(job.question, job.history)
    # 追问时带上一个问题一起检索（"那如果是 5 级呢"）
    query = " ".join([*(t.question for t in job.history[-1:]), job.question])
    found = await asyncio.to_thread(lambda: index.search(query, embedders.text_embedder()))
    stages = [(found, "\n\n".join(d.render() for d in found))] if found else []
    stages.append((list(index.docs.values()), index.full_text))
    for i, (material, text) in enumerate(stages):
        system = system_prompt(index.name, text)
        out.fallback = i > 0
        try:
            reply = await model.complete(system, user)
        except llms.LlmError as e:
            if e.billable:
                size = max_tokens_in(system, user)
                out.cost += job.price.cost_micro(size, 0, llms.MAX_OUTPUT_TOKENS)
            out.failed = True
            return out
        out.cost += job.price.cost_micro(reply.tokens_in, reply.tokens_cached, reply.tokens_out)
        out.checked = check(reply.text, material, job.question, require_quote=s.require_quote)
        if out.checked.accepted:
            break
    if out.checked.reason != OFF_TOPIC:
        out.related = index.related(
            [c.code for c in out.checked.cites],
            [d.code for d in found if not d.is_patch],
            [*(t.question for t in job.history), job.question],
            [c for t in job.history for c in t.cites],
        )
    return out


async def answer_once(
    settings: RulSettings, price: LlmPrice, index: KbIndex, question: str, model: llms.RulesLlm
) -> tuple[Checked, int, bool, bool]:
    """发布前测试用：与线上走同一套流程，但不写库。返回 (结果, 费用, 是否兜底, 是否出错)。"""
    job = _Job(new_id(), settings, price, index, redact(question), ())
    out = await _run(job, model, seconds=None)
    return out.checked, out.cost, out.fallback, out.failed


# ---------- 第三步：保存和结算 ----------


async def _complete(
    session: AsyncSession,
    msg: QaMessage,
    c: Checked,
    *,
    failed: bool = False,
    related: list[str] | None = None,
    at: Situation | None = None,
) -> None:
    msg.status = FAILED if failed else DONE
    msg.result = ERROR if failed else c.reason
    msg.answer = c.answer if msg.result == ANSWERED else FIXED[msg.result]
    msg.conclusion = c.conclusion or None
    msg.details = [{"label": label, "text": text} for label, text in c.details]
    msg.related = related or []
    msg.cites = [asdict(x) for x in c.cites]
    msg.inferred = c.inferred
    if msg.result == ANSWERED:
        link = await lessons.explain(session, msg.kb_id, at, [x.code for x in c.cites], msg.unit_id)
        msg.explain = link.model_dump(mode="json") if link else None
    msg.finished_at = clock.now()
    session.add(msg)
    await session.flush()
    await events.publish(
        session,
        "RULES_ASKED",
        {
            "message_id": str(msg.id),
            "kb_id": str(msg.kb_id),
            "result": msg.result,
            "fallback": msg.fallback,
            "reused": msg.reused,
            "inferred": msg.inferred,
            "duration_ms": msg.duration_ms,
            "review": msg.review,
            "learning": msg.unit_id is not None,
        },
    )


async def _settle(session: AsyncSession, msg: QaMessage, cost: int) -> None:
    if msg.reserved_micro:
        await ledger().settle(session, ref_id=msg.id, actual=cost)
    msg.cost_micro = cost


async def _finish(job: _Job, out: _Outcome, duration_ms: int) -> RuleMessageOut:
    async with UnitOfWork() as session:
        msg = await session.get(QaMessage, job.message_id, with_for_update=True)
        if msg is None:  # 等待期间账号注销，记录已删
            raise NotFound("RUL_SESSION_NOT_FOUND", "没有这次对话")
        if msg.status == PENDING:  # 否则已被定时任务按超时处理
            msg.fallback = out.fallback
            msg.duration_ms = duration_ms
            msg.review = out.review
            msg.tokens_in, msg.tokens_cached = out.tokens_in, out.tokens_cached
            await _settle(session, msg, out.cost)
            await _complete(
                session, msg, out.checked, failed=out.failed, related=out.related, at=job.at
            )
        return message_out(msg)


async def ask(data: RuleAskIn, *, principal: Principal, key: str) -> RuleMessageOut:
    """自己管理事务；调用方不能把它包在另一个事务里。"""
    async with UnitOfWork() as session:
        job = await _prepare(session, data, principal, key)
    if isinstance(job, RuleMessageOut):
        return job
    started = time.perf_counter()
    try:
        out = await _run(job)
        return await _finish(job, out, int((time.perf_counter() - started) * 1000))
    except BaseException:
        # 没有预料到的错误或被取消：马上收尾，不等定时清理（S30）
        await asyncio.shield(_abandon(job.message_id))
        raise


async def _abandon(message_id: uuid.UUID) -> None:
    try:
        async with UnitOfWork() as session:
            msg = await session.get(QaMessage, message_id, with_for_update=True)
            if msg is not None and msg.status == PENDING:
                await _settle(session, msg, msg.reserved_micro)
                await _complete(session, msg, Checked(ERROR), failed=True)
    except Exception:
        log.exception("rul_abandon_failed")  # 留给每分钟的清理；不能盖住原来的错误


async def keep(kb_id: uuid.UUID, question: str, c: Checked, *, principal: Principal) -> bool:
    """把发布前测试答对的回答存成这份规则库的预答，不调用模型（S34 §6a）。已有可用的就不存。"""
    assert principal.user_id is not None and c.reason == ANSWERED
    async with UnitOfWork() as session:
        kb = await session.get(RuleKb, kb_id)
        if kb is None or kb.status != PUBLISHED:
            raise NotFound("RUL_KB_NOT_FOUND", "没有这份已发布的规则库")
        text = redact(question)
        digest = question_hash(text)
        if await _rejected(session, kb.id, digest) or await _reusable(session, kb, digest, []):
            return False
        now = clock.now()
        chat = QaSession(
            id=new_id(),
            store_id=current_store_id(),
            edition_id=kb.edition_id,
            user_id=principal.user_id,
            created_at=now,
        )
        session.add(chat)
        await session.flush()
        msg = QaMessage(
            id=new_id(),
            store_id=current_store_id(),
            session_id=chat.id,
            kb_id=kb.id,
            user_id=principal.user_id,
            business_day=await str_service.business_day(session),
            idempotency_key=str(new_id()),
            status=PENDING,
            question=text,
            question_hash=digest,
            engine=engine_name(kb.format),
            follow_up=False,
            exts=[],
            fallback=False,
            reused=False,
            reserved_micro=0,
            cost_micro=0,
            created_at=now,
        )
        related = (await load_index(session, kb)).related([x.code for x in c.cites], [], [text])
        await _complete(session, msg, c, related=related)
        return True


async def cost_of(message_id: uuid.UUID) -> int:
    async with UnitOfWork() as session:
        msg = await session.get(QaMessage, message_id)
        return msg.cost_micro if msg else 0


# ---------- 查看、反馈、清理 ----------


async def get_session_out(
    session: AsyncSession, session_id: uuid.UUID, *, principal: Principal
) -> RuleChatOut:
    chat = await session.get(QaSession, session_id)
    if chat is None or chat.user_id != principal.user_id:
        raise NotFound("RUL_SESSION_NOT_FOUND", "没有这次对话")
    rows = await session.scalars(
        select(QaMessage)
        .where(QaMessage.session_id == session_id)
        .order_by(QaMessage.created_at, QaMessage.id)
    )
    return RuleChatOut(
        id=chat.id, edition_id=chat.edition_id, messages=[message_out(m) for m in rows]
    )


async def _own_message(
    session: AsyncSession, message_id: uuid.UUID, principal: Principal, *, lock: bool = False
) -> QaMessage:
    msg = await session.get(QaMessage, message_id, with_for_update=lock)
    if msg is None or msg.user_id != principal.user_id:
        raise NotFound("RUL_MESSAGE_NOT_FOUND", "没有这条回答")
    return msg


NOTE_ORDER = ("ERRATA", "FAQ", "UNCLEAR", "HOUSE", "PITFALL")


def _original(text: str, language: str) -> Literal["EN", "OTHER"] | None:
    """是不是中文看文字；是哪种外文看规则库登记的语言，认不出就只说是外文。"""
    if chinese(text):
        return None
    return "EN" if language.strip().lower().startswith(("英", "en")) else "OTHER"


async def entries(
    session: AsyncSession, message_id: uuid.UUID, *, principal: Principal
) -> list[RuleEntry]:
    """这条回答引用的规则条目。只能从自己的回答进来，没有列出全部条目的接口。

    引用的是补丁卡时，给出它挂靠的小节，补丁卡列在小节下面。
    """
    msg = await _own_message(session, message_id, principal)
    kb = await session.get(RuleKb, msg.kb_id)
    if kb is None or not msg.cites:
        return []
    docs = (await load_index(session, kb)).docs
    quotes = {c["code"]: c["quotes"] for c in msg.cites}
    shown: list[str] = [c for c in quotes if c in docs and not docs[c].is_patch]
    inside = {x for c in shown for x in (c, *docs[c].covers)}
    for c in quotes:
        d = docs.get(c)
        if d and d.is_patch and not inside & set(d.sections):
            shown += [x for x in d.sections[:2] if x not in shown]
    texts: dict[str, str] = {}  # 按整份资料判断语言，单独一段可能只有数字
    for d in docs.values():
        if not d.is_patch:
            texts[d.doc] = texts.get(d.doc, "") + d.text
    # 来历单独取：补标来历不改内容版本号，缓存的索引里没有
    origins = dict(
        (
            await session.execute(
                select(RuleSection.code, RuleSection.origin).where(
                    RuleSection.kb_id == kb.id, RuleSection.code.in_(shown)
                )
            )
        )
        .tuples()
        .all()
    )
    out = []
    for code in shown:
        d = docs[code]
        here = {code, *d.covers}
        notes = [p for p in docs.values() if p.is_patch and here & set(p.sections)]
        notes.sort(key=lambda p: NOTE_ORDER.index(p.kind))
        out.append(
            RuleEntry(
                label=d.label,
                title="" if d.text.startswith(d.title) else d.title,  # 正文开头已有，不重复
                original=_original(texts[d.doc], kb.language),
                origin=origins.get(code),  # type: ignore[arg-type]
                segments=[
                    RuleSegment(text=t, marked=m) for t, m in mark(d.text, quotes.get(code, []))
                ],
                notes=[
                    RuleNote(
                        kind=p.kind,  # type: ignore[arg-type]
                        basis=p.label,
                        text=display(p.text),
                        marked=p.code in quotes,
                    )
                    for p in notes
                ],
            )
        )
    return out


async def feedback(
    session: AsyncSession, message_id: uuid.UUID, data: RuleFeedbackIn, *, principal: Principal
) -> RuleMessageOut:
    msg = await _own_message(session, message_id, principal, lock=True)
    if msg.status == PENDING:
        raise Conflict("RUL_IN_PROGRESS", "这个问题还在处理")
    # 先记"有误"再补原因；没带原因的重复提交不清掉已有的
    reason = data.reason or (msg.feedback_reason if not data.helpful else None)
    if (msg.helpful, msg.feedback_reason) != (data.helpful, reason):
        msg.helpful, msg.feedback_reason = data.helpful, reason
        await events.publish(
            session,
            "RULES_FEEDBACK",
            {
                "message_id": str(msg.id),
                "kb_id": str(msg.kb_id),
                "helpful": data.helpful,
                "reason": reason,
            },
        )
    return message_out(msg)


async def sweep(session: AsyncSession) -> int:
    """进程中断留下的提问：标为失败，费用按预留的最大值计入。"""
    rows = list(
        await session.scalars(
            select(QaMessage)
            .where(
                QaMessage.status == PENDING,
                QaMessage.created_at < clock.now() - PENDING_TIMEOUT,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for msg in rows:
        await _settle(session, msg, msg.reserved_micro)
        await _complete(session, msg, Checked(ERROR), failed=True)
    return len(rows)


async def purge(session: AsyncSession) -> None:
    """删除超过保留期的问答。费用汇总不含个人信息，保留。"""
    before = clock.now() - timedelta(days=(await get_settings(session)).retention_days)
    await session.execute(delete(QaMessage).where(QaMessage.created_at < before))
    await session.execute(
        delete(QaSession).where(
            QaSession.created_at < before,
            ~exists().where(QaMessage.session_id == QaSession.id),
        )
    )


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销：先把没结算的费用结掉，再删记录。"""
    for msg in await session.scalars(
        select(QaMessage)
        .where(QaMessage.user_id == user_id, QaMessage.status == PENDING)
        .with_for_update()
    ):
        await _settle(session, msg, msg.reserved_micro)
        await session.execute(update(QaMessage).where(QaMessage.id == msg.id).values(status=FAILED))
    await session.flush()
    await session.execute(delete(QaMessage).where(QaMessage.user_id == user_id))
    await session.execute(delete(QaSession).where(QaSession.user_id == user_id))


async def _days(session: AsyncSession, first: date) -> list[RulDay]:
    def times(*cond: ColumnElement[bool]) -> ColumnElement[int]:
        return func.count().filter(*cond)

    def total(col: InstrumentedAttribute[Any]) -> ColumnElement[int]:
        return func.coalesce(func.sum(col), 0)

    q = QaMessage
    rows = await session.execute(
        select(
            q.business_day,
            func.count(),
            times(q.reused),
            times(q.review.is_not(None)),
            times(q.review == whole.DIFF),
            times(q.review == whole.BROKEN),
            times(q.status == FAILED),
            total(q.tokens_in),
            total(q.tokens_cached),
            total(q.cost_micro),
        )
        .where(q.store_id == current_store_id(), q.business_day >= first)
        .group_by(q.business_day)
        .order_by(q.business_day.desc())
    )
    names = list(RulDay.model_fields)
    return [RulDay(**dict(zip(names, r, strict=True))) for r in rows]


async def status(session: AsyncSession) -> RulStatus:
    day = await str_service.business_day(session)
    reserved, settled = await ledger().totals(session, day)
    count = await session.scalar(
        select(func.count()).where(
            RuleKb.store_id == current_store_id(), RuleKb.status == PUBLISHED
        )
    )
    first = day - timedelta(days=STATUS_DAYS - 1)
    return RulStatus(
        llm=llms.rules_llm().name,
        vector_ready=await asyncio.to_thread(embedders.text_embedder) is not None,
        published=count or 0,
        spent_micro_today=settled,
        reserved_micro_today=reserved,
        days=await _days(session, first),
    )
