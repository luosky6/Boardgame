"""提问（S24a spec §4，plan §4）。

三步：短事务里检查并预留费用 → 不占数据库连接地检索和调用模型 → 短事务里保存并结算。
模型最多调用两次：先用检索到的小节，没有得到答案再用整本规则。
"""

import asyncio
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import events
from app.rul.adapters import embedder as embedders
from app.rul.adapters import llm as llms
from app.rul.models import (
    ANSWERED,
    DONE,
    ERROR,
    FAILED,
    NOT_IN_RULES,
    OFF_TOPIC,
    PENDING,
    PUBLISHED,
    TEACH,
    UNCLEAR,
    QaDailyCost,
    QaMessage,
    QaSession,
    RuleKb,
)
from app.rul.schemas import (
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
from app.rul.service.retrieval import CONTEXT_MAX_CHARS, KbIndex, load_index
from app.rul.service.settings import get_settings
from app.rul.service.texts import display, mark, question_hash, redact, squash
from app.ses import service as ses
from app.str import service as str_service

PENDING_TIMEOUT = timedelta(minutes=5)

# 固定话术：这些情况不显示模型写的内容（rules-assistant §4）
FIXED = {
    NOT_IN_RULES: "规则书未作说明，可与同桌事先约定，或由店员协助确认。",
    UNCLEAR: "规则书对此没有明确规定，可由店员协助约定。",
    OFF_TOPIC: "这里只解答当前桌游的规则，其他事宜可联系店员。",
    TEACH: "可由店员为全桌讲解。",
    ERROR: "暂时无法回答，请稍后再试，或联系店员。",
}


def engine_name() -> str:
    return f"{llms.rules_llm().name}/{PROMPT_VERSION}"


# ---------- 费用 ----------


def cost_micro(s: RulSettings, tokens_in: int, tokens_cached: int, tokens_out: int) -> int:
    total = tokens_in * s.price_in + tokens_cached * s.price_cached + tokens_out * s.price_out
    return -(-total // 1000)


def _max_cost(s: RulSettings, prompt_chars: int) -> int:
    # 中文大约每字不到 1 个 token；按每字 1 个算，偏高
    return cost_micro(s, prompt_chars, 0, llms.MAX_OUTPUT_TOKENS)


async def _lock_day(session: AsyncSession, day: date) -> QaDailyCost:
    """锁住当天的费用行。提问的检查和预留都在这把锁里，所以次数和费用都不会并发超限。"""
    key = {"store_id": current_store_id(), "business_day": day}
    await session.execute(insert(QaDailyCost).values(**key).on_conflict_do_nothing())
    row = await session.scalar(
        select(QaDailyCost)
        .where(QaDailyCost.store_id == key["store_id"], QaDailyCost.business_day == day)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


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
        helpful=m.helpful,
        feedback_reason=m.feedback_reason,  # type: ignore[arg-type]
        created_at=m.created_at,
    )


# ---------- 第一步：检查和预留 ----------


@dataclass(frozen=True)
class _Job:
    message_id: uuid.UUID
    settings: RulSettings
    index: KbIndex
    question: str
    history: tuple[Turn, ...]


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


async def _reusable(session: AsyncSession, kb: RuleKb, digest: str) -> QaMessage | None:
    """同一知识库、同一模型下文字完全相同的问题。有人反馈"答得不对"之后不再复用。"""
    same = (QaMessage.kb_id == kb.id, QaMessage.question_hash == digest)
    if await session.scalar(select(exists().where(*same, QaMessage.helpful.is_(False)))):
        return None
    return await session.scalar(
        select(QaMessage)
        .where(
            *same,
            QaMessage.engine == engine_name(),
            QaMessage.status == DONE,
            QaMessage.result == ANSWERED,
            QaMessage.follow_up.is_(False),
        )
        .order_by(QaMessage.created_at.desc())
        .limit(1)
    )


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
    daily = await _lock_day(session, day)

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
    await _check_limits(session, s, user_id, table_id, day)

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
        engine=engine_name(),
        follow_up=bool(history),
        details=[],
        related=[],
        cites=[],
        inferred=False,
        fallback=False,
        reused=False,
        reserved_micro=0,
        cost_micro=0,
        created_at=now,
    )
    # 不需要调用模型的两种情况：要完整教学、同样的问题刚答过
    if wants_teaching(question):
        await _complete(session, msg, Checked(TEACH))
        return message_out(msg)
    if not history and (old := await _reusable(session, kb, digest)) is not None:
        msg.reused = True
        await _complete(session, msg, _restore(old), related=old.related)
        return message_out(msg)

    index = await load_index(session, kb)
    talk = len(user_prompt(question, history)) + len(SYSTEM)
    # 检索一次加整本一次；每条资料另有编号和出处，多留一些
    reserve = _max_cost(s, talk + CONTEXT_MAX_CHARS + 8000)
    reserve += _max_cost(s, talk + len(index.full_text))
    if daily.reserved_micro + daily.settled_micro + reserve > s.daily_budget_micro:
        raise AppError("RUL_BUDGET", "桌游助手今天的额度用完了，请找店员", status_code=429)
    daily.reserved_micro += reserve
    msg.reserved_micro = reserve
    session.add(msg)
    await session.flush()
    return _Job(msg.id, s, index, question, history)


# ---------- 第二步：检索和调用模型 ----------


@dataclass
class _Outcome:
    checked: Checked
    cost: int = 0
    fallback: bool = False
    failed: bool = False
    related: list[str] = field(default_factory=list)


async def _run(job: _Job, model: llms.RulesLlm | None = None) -> _Outcome:
    s, index, out = job.settings, job.index, _Outcome(Checked(NOT_IN_RULES))
    model = model or llms.rules_llm()
    user = user_prompt(job.question, job.history)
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
                out.cost += _max_cost(s, len(system) + len(user))
            out.failed = True
            return out
        out.cost += cost_micro(s, reply.tokens_in, reply.tokens_cached, reply.tokens_out)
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
    settings: RulSettings, index: KbIndex, question: str, model: llms.RulesLlm
) -> tuple[Checked, int, bool, bool]:
    """发布前测试用：与线上走同一套流程，但不写库。返回 (结果, 费用, 是否兜底, 是否出错)。"""
    out = await _run(_Job(new_id(), settings, index, redact(question), ()), model)
    return out.checked, out.cost, out.fallback, out.failed


# ---------- 第三步：保存和结算 ----------


async def _complete(
    session: AsyncSession,
    msg: QaMessage,
    c: Checked,
    *,
    failed: bool = False,
    related: list[str] | None = None,
) -> None:
    msg.status = FAILED if failed else DONE
    msg.result = ERROR if failed else c.reason
    msg.answer = c.answer if msg.result == ANSWERED else FIXED[msg.result]
    msg.conclusion = c.conclusion or None
    msg.details = [{"label": label, "text": text} for label, text in c.details]
    msg.related = related or []
    msg.cites = [asdict(x) for x in c.cites]
    msg.inferred = c.inferred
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
        },
    )


async def _settle(session: AsyncSession, msg: QaMessage, cost: int) -> None:
    daily = await _lock_day(session, msg.business_day)
    daily.reserved_micro -= msg.reserved_micro
    daily.settled_micro += cost
    msg.cost_micro = cost


async def _finish(job: _Job, out: _Outcome, duration_ms: int) -> RuleMessageOut:
    async with UnitOfWork() as session:
        msg = await session.get(QaMessage, job.message_id, with_for_update=True)
        if msg is None:  # 等待期间账号注销，记录已删
            raise NotFound("RUL_SESSION_NOT_FOUND", "没有这次对话")
        if msg.status == PENDING:  # 否则已被定时任务按超时处理
            msg.fallback = out.fallback
            msg.duration_ms = duration_ms
            await _settle(session, msg, out.cost)
            await _complete(session, msg, out.checked, failed=out.failed, related=out.related)
        return message_out(msg)


async def ask(data: RuleAskIn, *, principal: Principal, key: str) -> RuleMessageOut:
    """自己管理事务；调用方不能把它包在另一个事务里。"""
    async with UnitOfWork() as session:
        job = await _prepare(session, data, principal, key)
    if isinstance(job, RuleMessageOut):
        return job
    started = time.perf_counter()
    out = await _run(job)
    return await _finish(job, out, int((time.perf_counter() - started) * 1000))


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


NOTE_ORDER = ("ERRATA", "FAQ", "UNCLEAR", "PITFALL")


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
    out = []
    for code in shown:
        d = docs[code]
        here = {code, *d.covers}
        notes = [p for p in docs.values() if p.is_patch and here & set(p.sections)]
        notes.sort(key=lambda p: NOTE_ORDER.index(p.kind))
        out.append(
            RuleEntry(
                label=d.label,
                title=d.title,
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


async def status(session: AsyncSession) -> RulStatus:
    day = await str_service.business_day(session)
    daily = await session.get(QaDailyCost, (current_store_id(), day))
    count = await session.scalar(
        select(func.count()).where(
            RuleKb.store_id == current_store_id(), RuleKb.status == PUBLISHED
        )
    )
    return RulStatus(
        llm=llms.rules_llm().name,
        vector_ready=await asyncio.to_thread(embedders.text_embedder) is not None,
        published=count or 0,
        spent_micro_today=daily.settled_micro if daily else 0,
        reserved_micro_today=daily.reserved_micro if daily else 0,
    )
