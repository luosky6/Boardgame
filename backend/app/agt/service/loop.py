"""一轮提问（S27a plan §4）：分流 → 基础查询 / 规则问答 / agent 循环。

- 不在事务里调用模型：准备、每一步的预留和结算、收尾各用自己的短事务（同 RUL）。
- 同一人同时只能有一轮在跑（数据库部分唯一索引），重复提交按幂等键原样返回。
- 每轮有步数、时间、费用三个上限；到了就停，已有的卡片照常返回。
"""

import asyncio
import json
import logging
import random
import time
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.adapters import llm as llms
from app.agt.models import (
    AGENT,
    BASIC,
    DONE,
    FAILED,
    LIMIT,
    REF_AGT,
    RULE,
    RUNNING,
    STOPPED,
    VISITOR,
    AgtMessage,
    AgtStep,
    AgtTurn,
)
from app.agt.schemas import AgentOut, AgtHome, AgtSettings, Card, TurnIn, TurnOut
from app.agt.service import ledger, tools
from app.agt.service.route import about_store, language_of, questions, rule_follow_up, wants_agent
from app.agt.service.settings import get_settings
from app.agt.service.subject import Subject, subject_of
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import dicts
from app.plt.service.llm_price import LlmPrice, get_price
from app.rul import service as rul
from app.str import service as str_service

log = logging.getLogger(__name__)

STOP_TEXT = {
    "STEPS": "这个问题步骤太多，我先停在这里。可以换个说法，或者分开问。",
    "TIME": "查询用时太长，我先停在这里，请稍后再试。",
    "BUDGET": "今天的助手额度用完了，先停在这里。需要的话请找店员。",
    "LENGTH": "回答没有写完，可以分开问。",
    "ERROR": "助手暂时出了点问题，请稍后再试，或者找店员。",
    "USER": "已停止。",
}

# 只带同一次对话、最近这么久的历史；和页面保留对话的时间一致（占位，open-questions 195）
HISTORY_TTL = timedelta(hours=6)
RETRY_WAITS = (1.0, 2.0)  # 服务商限流、连不上时的等待秒数（占位，open-questions 196）
# 基础查询在历史里只写类别，不写空桌数等会变的结果
SHOWN = {
    "GAME_FORM": "选桌游要先选的条件",
    "GAMES": "可以玩的桌游",
    "TABLES": "空桌",
    "HOURS": "营业时间",
    "PRICES": "价格",
    "TITLE": "桌游",
}

SYSTEM = "\n".join(
    [
        "你是桌游店的门店助手，回答顾客和店员关于本店的问题。",
        "规则：",
        "1. 只根据工具返回的数据回答；工具没有给出的信息，直接说不知道或请对方问店员，"
        "不要猜，不要把没有的数据当作 0。空桌、桌况、营业时间、预约、积分等实时信息，"
        "每次都要重新调用工具，不能沿用前面对话里的结果。",
        "2. 桌游规则问题必须调用 rules_answer，不能自己回答。"
        "规则回答已经原样展示给用户，你不要复述、改写或补充。",
        "3. 金额单位是分，回答时换算成元；桌费以前台结账为准。",
        "4. 你自己不能办理任何事。用户要办的事如果有 propose_ 开头的工具，就用它出一张待确认卡片，"
        "然后请用户点卡片上的确认；卡片还没确认，不能说已经办好。没有对应工具的"
        "（入桌、点单、付款、结账、改设置等），告诉用户去哪个页面或找店员。",
        "5. 回答简短，用提问的语言（中文、英文或日文），不超过 120 字；"
        "结果已经以卡片显示的，不要逐条重复，概括一句即可。",
        "6. 经营数据只能用 analyze_ 开头的工具返回的数字，不能自己估算、补数或算出报表里没有的指标"
        "（环比用 vs_previous）；数据为空就说没有数据。说数字时注明来源和时间范围"
        "（同一来源说一次即可）。原因分析和建议放在数据后面，标明仅供参考。经营分析可以到 300 字。",
    ]
)

# 提示词是中文，真实模型常常忽略"用提问的语言"，所以由程序判断后写明
LANG_TEXT = {"en": "；请用英文回答", "ja": "；请用日文回答"}


def estimate_tokens(text: str) -> int:
    """偏高的估算：中文每字算 1 个 token，其他字符每 3 个算 1 个。"""
    wide = sum(1 for ch in text if ord(ch) > 0x2E7F)
    return wide + (len(text) - wide) // 3 + 1


def _max_cost(
    price: LlmPrice,
    system: str,
    msgs: list[llms.Message],
    specs: list[llms.ToolSpec],
    max_tokens: int = llms.MAX_OUTPUT_TOKENS,
) -> int:
    raw = system + json.dumps(
        [[b.__dict__ for b in m.blocks] for m in msgs], ensure_ascii=False, default=str
    )
    raw += json.dumps([t.__dict__ for t in specs], ensure_ascii=False)
    return price.hold_micro(estimate_tokens(raw), max_tokens)


# ---------- 准备 ----------


@dataclass
class Prepared:
    turn_id: uuid.UUID
    who: Subject
    day: date
    settings: AgtSettings
    price: LlmPrice
    free_form: bool
    replay: TurnOut | None = None


async def _free_form(session: AsyncSession, who: Subject, s: AgtSettings) -> bool:
    if not (await rul.get_rul_settings(session)).enabled:
        return False
    if who.kind != VISITOR:
        return True
    # 没登录的访客始终不能自由提问（用户 2026-12-22 决定，open-questions 169）
    return who.user_id is not None and s.visitor_free_form


async def home(principal: Principal | None, *, network: str, visitor: str) -> AgtHome:
    async with UnitOfWork() as session:
        who = await subject_of(session, principal, network=network, visitor=visitor)
        s = await get_settings(session)
        free = await _free_form(session, who, s)
        day = await str_service.business_day(session)
        spent = free and await ledger.exhausted(session, who, day)
    return AgtHome(free_form=free, exhausted=bool(spent))


async def _prepare(
    data: TurnIn, principal: Principal | None, *, network: str, key: str, route: str
) -> Prepared:
    async with UnitOfWork() as session:
        who = await subject_of(session, principal, network=network, visitor=data.visitor or "")
        s = await get_settings(session)
        price = await get_price(session)
        old = await session.scalar(
            select(AgtTurn).where(
                AgtTurn.store_id == current_store_id(),
                AgtTurn.subject_key == who.key,
                AgtTurn.idempotency_key == key,
            )
        )
        day = await str_service.business_day(session)
        free = await _free_form(session, who, s)
        if old is not None:
            if old.result is None and old.status == RUNNING:
                raise Conflict("AGT_BUSY", "上一个问题还在处理，请稍等")
            if old.result is None:
                raise Conflict("AGT_FAILED", "上次没有问成，请重新发送")
            return Prepared(old.id, who, day, s, price, free, TurnOut.model_validate(old.result))
        turn = AgtTurn(
            id=new_id(),
            store_id=current_store_id(),
            subject_kind=who.kind,
            subject_key=who.key,
            business_day=day,
            idempotency_key=key,
            route=route,
            status=RUNNING if route != BASIC else DONE,
            started_at=clock.now(),
        )
        session.add(turn)
        try:
            await session.flush()
        except IntegrityError as e:
            raise Conflict("AGT_BUSY", "上一个问题还在处理，请稍等") from e
    return Prepared(turn.id, who, day, s, price, free)


# ---------- 收尾 ----------


@dataclass
class Trace:
    steps: list[AgtStep] = field(default_factory=list)
    model_steps: int = 0
    tokens: list[int] = field(default_factory=lambda: [0, 0, 0])
    cost: int = 0
    cards: int = 0  # S27b 本轮出的卡片数

    def add(
        self,
        kind: str,
        *,
        tool: str | None = None,
        outcome: str = "OK",
        reason: str | None = None,
        ms: int = 0,
        cost: int = 0,
    ) -> None:
        self.steps.append(
            AgtStep(
                id=new_id(),
                turn_id=uuid.UUID(int=0),
                seq=len(self.steps) + 1,
                kind=kind,
                tool=tool,
                outcome=outcome,
                reason_code=reason,
                duration_ms=ms,
                cost_micro=cost,
            )
        )
        self.cost += cost


async def _finish(
    p: Prepared,
    out: TurnOut,
    *,
    route: str,
    status: str = DONE,
    stop: str | None = None,
    trace: Trace | None = None,
    asked: TurnIn | None = None,
) -> TurnOut:
    trace = trace or Trace()
    async with UnitOfWork() as session:
        turn = await session.get(AgtTurn, p.turn_id, with_for_update=True)
        assert turn is not None
        turn.route = route
        # 已经被定时清理标为失败的，不改回来
        if route == BASIC or turn.status == RUNNING:
            turn.status = status
            turn.stop_reason = stop
        await ledger.settle_turn(session, turn.id)  # 兜底：结算时恰好超时等，不留下预留
        turn.steps = trace.model_steps
        turn.tokens_in, turn.tokens_cached, turn.tokens_out = trace.tokens
        turn.cost_micro = await ledger.turn_cost(session, turn.id)  # 以账本为准
        turn.cards = trace.cards
        turn.result = out.model_dump(mode="json")
        turn.finished_at = clock.now()
        for st in trace.steps:
            st.turn_id = p.turn_id
            session.add(st)
        if asked is not None and p.who.user_id is not None:
            session.add(
                AgtMessage(
                    id=new_id(),
                    store_id=current_store_id(),
                    user_id=p.who.user_id,
                    question=rul.redact(asked.text),
                    answer_text=await _remembered(session, out, asked),
                    chat_id=asked.chat_id,
                    route=route,
                    edition_id=asked.edition_id,
                    created_at=clock.now(),
                )
            )
    return out


async def _remembered(session: AsyncSession, out: TurnOut, asked: TurnIn) -> str:
    """下一轮给模型看的"上一轮回答"：不带实时结果，也不带规则内容（防止助手自己讲规则）。"""
    if out.agent is not None:
        if out.agent.stopped:
            return f"（没有答完：{STOP_TEXT[out.agent.stopped]}）"
        return out.agent.text or "（已用卡片显示结果）"
    if out.rule is not None and out.rule.result == "ERROR":
        return f"（没有答完：{STOP_TEXT['ERROR']}）"
    if out.rule is not None:
        name = await rul.edition_name(session, asked.edition_id) if asked.edition_id else None
        return f"（{f'《{name}》' if name else ''}的规则问题，已原样显示回答）"
    if out.basic is not None:
        title = f"《{out.basic.title.name}》" if out.basic.title else ""
        return f"（已用卡片显示：{SHOWN.get(out.basic.kind, '说明')}{title}）"
    return f"（没有答完：{STOP_TEXT['BUDGET']}）"


async def _abort(p: Prepared, reason: str) -> None:
    """没有预料到的错误或连接断开：立即收尾，不等定时清理（S30）。已经收尾的不动。"""
    try:
        async with UnitOfWork() as session:
            turn = await session.get(AgtTurn, p.turn_id, with_for_update=True)
            if turn is None or turn.status != RUNNING:
                return
            await ledger.settle_turn(session, turn.id)
            turn.cost_micro = await ledger.turn_cost(session, turn.id)
            turn.status = FAILED
            turn.stop_reason = reason[:32]
            turn.finished_at = clock.now()
    except Exception:
        # 收尾也失败（例如数据库断开）：留给每分钟的清理；不能盖住原来的错误
        log.exception("agt_abort_failed")


async def _guarded(p: Prepared, work: Awaitable[TurnOut]) -> TurnOut:
    try:
        return await work
    except AppError as e:
        await asyncio.shield(_abort(p, e.code))
        raise
    except Exception:
        await asyncio.shield(_abort(p, "INTERNAL"))
        raise
    except BaseException:
        await asyncio.shield(_abort(p, "CANCELLED"))
        raise


# ---------- 一轮 ----------


async def turn(data: TurnIn, principal: Principal | None, *, network: str, key: str) -> TurnOut:
    """自己管理事务；调用方不能把它包在另一个事务里。"""
    text = data.text
    # 选好桌游后说"开始初次教学"：直接到规则问答，不调用模型（S31）
    teach = data.edition_id is not None and rul.wants_teaching(text)
    if principal and (teach or await _follows_rule(data, principal)):
        # 接着上一个规则问题问：直接回到规则问答，它有自己的历史（S30）
        p = await _prepare(data, principal, network=network, key=key, route=RULE)
        return p.replay or await _guarded(p, _rule_turn(p, data, principal, network=network))
    async with UnitOfWork() as session:
        who = await subject_of(session, principal, network=network, visitor=data.visitor or "")
        free = await _free_form(session, who, await get_settings(session))
        basic: rul.BasicOut | None = None
        if not (free and wants_agent(text)):
            basic = await rul.basic_query(
                session,
                rul.BasicQueryIn(text=text, visitor=data.visitor),
                principal=principal,
                network=network,
            )
    if (
        free
        and basic is not None
        and basic.kind == "RULES_LOCKED"
        and who.kind != VISITOR
        and not data.edition_id
    ):
        basic = None  # 店员、在桌顾客没选桌游就问规则：交给助手按桌游名查
    if basic is not None and basic.kind not in ("ASK_RULES", "UNKNOWN"):
        p = await _prepare(data, principal, network=network, key=key, route=BASIC)
        out = TurnOut(route="BASIC", basic=basic)
        return p.replay or await _finish(p, out, route=BASIC, asked=data)
    if basic is not None and basic.kind == "ASK_RULES" and data.edition_id and principal:
        p = await _prepare(data, principal, network=network, key=key, route=RULE)
        return p.replay or await _guarded(p, _rule_turn(p, data, principal, network=network))
    if not free:
        listed = basic or rul.BasicOut(kind="UNKNOWN")
        if listed.kind == "ASK_RULES":  # 能问规则但没选桌游：前端让用户先选
            p = await _prepare(data, principal, network=network, key=key, route=BASIC)
            out = TurnOut(route="BASIC", basic=listed)
            return p.replay or await _finish(p, out, route=BASIC, asked=data)
        return TurnOut(route="LIST", basic=rul.BasicOut(kind="UNKNOWN"))
    p = await _prepare(data, principal, network=network, key=key, route=AGENT)
    return p.replay or await _guarded(p, _agent(p, data, network=network))


async def _rule_turn(p: Prepared, data: TurnIn, principal: Principal, *, network: str) -> TurnOut:
    msg = await rul.ask_rules(
        rul.RuleAskIn(
            edition_id=data.edition_id,  # type: ignore[arg-type]
            question=data.text,
            session_id=data.rule_session_id,
            lesson=data.lesson,
        ),
        principal=principal,
        key=f"agt:{p.turn_id}",
    )
    if msg.result == "OFF_TOPIC" and p.free_form:
        return await _agent(p, data, network=network)
    return await _finish(p, TurnOut(route="RULE", rule=msg), route=RULE, asked=data)


def _same_chat(user_id: uuid.UUID, chat_id: str | None) -> list[ColumnElement[bool]]:
    return [
        AgtMessage.store_id == current_store_id(),
        AgtMessage.user_id == user_id,
        AgtMessage.chat_id == chat_id if chat_id else AgtMessage.chat_id.is_(None),
        AgtMessage.created_at > clock.now() - HISTORY_TTL,
    ]


async def _follows_rule(data: TurnIn, principal: Principal) -> bool:
    """正在看讲解时提问（S31）；或同一次对话的上一轮是这款桌游的规则问答，这句又是接着问的。"""
    if principal.user_id and data.edition_id and data.lesson and data.lesson.unit_id:
        return not about_store(data.text)
    if (
        principal.user_id is None
        or not (data.edition_id and data.rule_session_id)
        or data.last_topic
        or not rule_follow_up(data.text)
    ):
        return False
    async with UnitOfWork() as session:
        last = await session.scalar(
            select(AgtMessage)
            .where(*_same_chat(principal.user_id, data.chat_id))
            .order_by(AgtMessage.created_at.desc(), AgtMessage.id.desc())
            .limit(1)
        )
    return last is not None and last.route == RULE and last.edition_id == data.edition_id


async def _history(p: Prepared, chat_id: str | None) -> list[llms.Message]:
    if p.who.user_id is None or p.settings.history_turns == 0:
        return []
    async with UnitOfWork() as session:
        rows = list(
            await session.scalars(
                select(AgtMessage)
                .where(*_same_chat(p.who.user_id, chat_id))
                .order_by(AgtMessage.created_at.desc(), AgtMessage.id.desc())
                .limit(p.settings.history_turns)
            )
        )
    out: list[llms.Message] = []
    for r in reversed(rows):
        at = r.created_at.astimezone(clock.DISPLAY_TZ)
        # 标上提问时间：真实模型会沿用旧回答里的空桌数等实时信息；标在回答上它会照抄进新回答
        # （2026-12-22 实测）
        asked = f"（{at:%m-%d %H:%M} 问的，之前的对话）{rul.redact(r.question)}"
        out.append(llms.Message("user", (llms.Text(asked),)))
        out.append(llms.Message("assistant", (llms.Text(rul.redact(r.answer_text)),)))
    return out


async def _agent(p: Prepared, data: TurnIn, *, network: str) -> TurnOut:
    async with UnitOfWork() as session:
        spent = await ledger.exhausted(session, p.who, p.day)
    if spent:
        return await _finish(p, TurnOut(route="LIMIT", limit="SUBJECT"), route=LIMIT, asked=data)

    s = p.settings
    ctx = tools.Ctx(
        who=p.who,
        network=network,
        visitor=data.visitor or "",
        turn_id=p.turn_id,
        edition_id=data.edition_id,
        rule_session_id=data.rule_session_id,
        table_id=data.table_id,
        card_minutes=s.card_minutes,
        card_limit=s.turn_cards,
    )
    offered = tools.available(p.who, list(s.disabled_tools))
    text = rul.redact(data.text)  # 手机号等不发给模型（store-assistant §7）
    if data.last_topic:
        text = f"（刚才点按钮查了：{SHOWN[data.last_topic]}）{text}"
    msgs = [
        *await _history(p, data.chat_id),
        llms.Message("user", (llms.Text(await intro(p.who, data.text) + text),)),
    ]
    trace = Trace()
    run = await run_loop(
        p, ctx, msgs, offered, Limits(steps=s.turn_steps, seconds=s.turn_seconds), trace
    )
    texts = [] if _rules_only(run, trace, data.text) else list(run.texts)
    if run.stop:
        texts.append(STOP_TEXT[run.stop])
    out = TurnOut(
        route="AGENT", agent=AgentOut(text="\n".join(texts), cards=run.cards, stopped=run.stop)
    )
    return await _finish(
        p,
        out,
        route=AGENT,
        status=run.status,
        stop=run.stop,
        trace=trace,
        asked=data,
    )


def _rules_only(run: LoopRun, trace: Trace, text: str) -> bool:
    """只问了规则、每个问题都有规则卡片：模型补的话没有新内容（"规则回答已显示"），不显示。

    用过别的工具，或问的比卡片多时要保留，否则会丢掉另一半回答。
    """
    called = {st.tool for st in trace.steps if st.kind == "TOOL"}
    return (
        run.stop is None
        and called == {"rules_answer"}
        and len(run.cards) >= max(1, questions(text))
    )


async def intro(who: Subject, text: str) -> str:
    async with UnitOfWork() as s:
        kind = await dicts.label(s, "agt.subject_kind", who.kind)
    now = clock.now().astimezone(clock.DISPLAY_TZ)
    return (
        f"（当前时间 {now:%Y-%m-%d %H:%M}；提问的人：{kind}"
        f"{LANG_TEXT.get(language_of(text), '')}）\n"
    )


# ---------- 循环（S27a 的一轮、S27d 工作台共用） ----------


@dataclass(frozen=True)
class Limits:
    steps: int
    seconds: int
    system: str = SYSTEM
    max_tokens: int = llms.MAX_OUTPUT_TOKENS
    turn_cap: int | None = None  # 为空 = 按身份的每轮上限；工作台店长不设上限时传一个很大的数


class Events:
    """循环过程中的事件。S27a 不需要，用这个什么都不做的默认实现；工作台另写一个推给页面。"""

    on_text: llms.OnText | None = None

    def stopped(self) -> bool:
        return False

    async def tool_started(self, call: llms.ToolCall) -> None:
        return None

    async def tool_finished(
        self, call: llms.ToolCall, res: tools.Outcome, ms: int, shown: str
    ) -> None:
        return None

    async def model_text(self, text: str) -> None:
        return None

    def model_busy(self, busy: bool) -> None:
        """调用模型前后各一次；工作台据此决定停止时要不要直接取消。"""
        return None


@dataclass
class LoopRun:
    texts: list[str]
    cards: list[Card]
    stop: str | None  # STEPS / TIME / BUDGET / LENGTH / ERROR / USER

    @property
    def status(self) -> str:
        if self.stop is None:
            return DONE
        return FAILED if self.stop == "ERROR" else STOPPED


async def run_loop(
    p: Prepared,
    ctx: tools.Ctx,
    msgs: list[llms.Message],
    offered: list[tools.Tool],
    limits: Limits,
    trace: Trace,
    events: Events | None = None,
) -> LoopRun:
    """调用模型 → 执行工具 → 交回结果，直到作答或到达上限。msgs 会被追加。"""
    ev = events or Events()
    s = p.settings
    specs = [llms.ToolSpec(t.name, t.description, t.schema()) for t in offered]
    cards: list[Card] = []
    texts: list[str] = []
    stop: str | None = None
    llm = llms.agent_llm()
    cap = limits.turn_cap if limits.turn_cap is not None else ledger.turn_cap(s, p.who.kind)
    budget = ledger.TurnBudget(p.turn_id, cap)
    token = ledger.current_turn.set(budget)
    try:
        async with asyncio.timeout(limits.seconds):
            while True:
                if ev.stopped():
                    stop = "USER"
                    break
                if trace.model_steps >= limits.steps:
                    stop = "STEPS"
                    break
                reply = await _model_step(p, llm, msgs, specs, trace, limits, ev)
                if reply is None:
                    stop = "BUDGET"
                    break
                if reply.text:
                    texts.append(reply.text)
                    await ev.model_text(reply.text)
                msgs.append(llms.Message("assistant", reply.blocks))
                if not reply.calls:
                    if reply.finish == "LENGTH":
                        stop = "LENGTH"
                    break
                if reply.finish == "LENGTH":
                    # 最后一个调用可能只写了一半：一个都不执行，让模型重新发出（S30）
                    msgs.append(llms.Message("user", _not_run(reply.calls, trace)))
                    continue
                results: list[llms.ToolResult] = []
                for call in reply.calls:
                    if ev.stopped():
                        # 已经开始的工具做完；没开始的不再执行，但要给模型一个结果占位
                        results.append(
                            llms.ToolResult(call.id, json.dumps({"error": "STOPPED"}), True)
                        )
                        continue
                    results.append(await _tool_step(ctx, call, s, trace, cards, ev))
                msgs.append(llms.Message("user", tuple(results)))
    except TimeoutError:
        stop = "TIME"
    except llms.LlmError:
        stop = "ERROR"
    except asyncio.CancelledError:
        if not ev.stopped():
            raise
        stop = "USER"  # 用户点了停止，正在输出的模型调用被取消
        if (task := asyncio.current_task()) is not None:
            task.uncancel()
    finally:
        ledger.current_turn.reset(token)
    trace.cards = len(ctx.cards)
    return LoopRun(texts, cards, stop)


def _not_run(calls: list[llms.ToolCall], trace: Trace) -> tuple[llms.ToolResult, ...]:
    why = {"error": "TRUNCATED", "message": "上一步太长，工具都没有执行；请分几次重新发出"}
    for c in calls:
        trace.add("TOOL", tool=c.name[:48], outcome="INVALID", reason="TRUNCATED")
    return tuple(llms.ToolResult(c.id, json.dumps(why, ensure_ascii=False), True) for c in calls)


async def _settle(step_id: uuid.UUID, amount: int) -> int:
    """结算一步。中途被取消或超时也要先做完，再把取消传出去（S30）。"""

    async def work() -> int:
        async with UnitOfWork() as session:
            return await ledger.settle(session, ref_type=REF_AGT, ref_id=step_id, actual=amount)

    task = asyncio.create_task(work())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


async def _model_step(
    p: Prepared,
    llm: llms.AgentLlm,
    msgs: list[llms.Message],
    specs: list[llms.ToolSpec],
    trace: Trace,
    limits: Limits,
    ev: Events,
) -> llms.StepReply | None:
    """预留 → 调模型 → 结算。额度不够返回 None。"""
    step_id = new_id()
    hold = _max_cost(p.price, limits.system, msgs, specs, limits.max_tokens)
    try:
        async with UnitOfWork() as session:
            await ledger.reserve(
                session, p.who, ref_type=REF_AGT, ref_id=step_id, amount=hold, day=p.day
            )
    except rul.BudgetExceeded as e:
        trace.add("MODEL", outcome="DENIED", reason=f"BUDGET_{e.scope}")
        return None
    trace.model_steps += 1
    started = time.perf_counter()
    ev.model_busy(True)
    sent = True  # 请求可能已经被受理；只是在等着重试时为 False，取消了也没有费用
    try:
        for wait in (*RETRY_WAITS, None):
            sent = True
            try:
                reply = await llm.step(
                    limits.system, msgs, specs, on_text=ev.on_text, max_tokens=limits.max_tokens
                )
                break
            except llms.LlmError as e:
                if not e.retry or e.billable or wait is None:
                    raise
                sent = False
                await asyncio.sleep(wait * (1 + random.random() / 2))  # noqa: S311
    except llms.LlmError as e:
        ev.model_busy(False)
        cost = await _settle(step_id, hold if e.billable else 0)
        trace.add("MODEL", outcome="ERROR", reason="LLM", ms=_ms(started), cost=cost)
        log.warning("agt_model_error billable=%s", e.billable)
        raise
    except BaseException:
        ev.model_busy(False)
        # 超时或停止被取消：对方可能已经计费，按预留值结算
        cost = await _settle(step_id, hold if sent else 0)
        trace.add("MODEL", outcome="ERROR", reason="TIMEOUT", ms=_ms(started), cost=cost)
        raise
    ev.model_busy(False)
    actual = p.price.cost_micro(reply.tokens_in, reply.tokens_cached, reply.tokens_out)
    await _settle(step_id, actual)
    trace.tokens[0] += reply.tokens_in
    trace.tokens[1] += reply.tokens_cached
    trace.tokens[2] += reply.tokens_out
    if reply.finish == "BLOCKED":
        trace.add("MODEL", outcome="ERROR", reason="BLOCKED", ms=_ms(started), cost=actual)
        raise llms.LlmError("被模型服务拦截或中断", billable=False)
    trace.add(
        "MODEL",
        reason="LENGTH" if reply.finish == "LENGTH" else None,
        ms=_ms(started),
        cost=actual,
    )
    return reply


async def _tool_step(
    ctx: tools.Ctx,
    call: llms.ToolCall,
    s: AgtSettings,
    trace: Trace,
    cards: list[Card],
    ev: Events,
) -> llms.ToolResult:
    started = time.perf_counter()
    await ev.tool_started(call)
    before = ctx.spent
    try:
        res = await tools.call(ctx, call.name, call.args, list(s.disabled_tools))
    except BaseException:
        trace.cost += ctx.spent - before  # 被停止或超时：已经花掉的搜索费用也要计入这一轮
        raise
    ms = _ms(started)
    trace.add(
        "TOOL",
        tool=call.name[:48],
        outcome=res.outcome,
        reason=res.reason,
        ms=ms,
        cost=ctx.spent - before,
    )
    if res.result is None:
        why = {"DENIED": "没有这个工具或无权使用", "INVALID": "参数不对，请改正后重新调用"}.get(
            res.outcome, "出错了"
        )
        if res.reason == "INTERNAL":
            why = "这一项暂时查不到"
        err: dict[str, object] = {"error": res.reason, "message": why}
        if res.problems:
            err["problems"] = res.problems
        shown = json.dumps(err, ensure_ascii=False)
        await ev.tool_finished(call, res, ms, shown)
        return llms.ToolResult(call.id, shown, True)
    if res.result.card is not None:
        cards.append(res.result.card)
    body = dict(res.result.for_model)
    if res.result.error:
        body["error"] = res.result.error
    shown = json.dumps(body, ensure_ascii=False, default=str)
    await ev.tool_finished(call, res, ms, shown)
    return llms.ToolResult(call.id, shown, res.result.error is not None)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


async def finish(
    p: Prepared, out: TurnOut, *, status: str, stop: str | None, trace: Trace
) -> TurnOut:
    """工作台的一轮收尾（S27d）：和 S27a 同样写运行记录，不写 agt_message。"""
    return await _finish(p, out, route=AGENT, status=status, stop=stop, trace=trace)
