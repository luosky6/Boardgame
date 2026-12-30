"""S30 门店助手运行可靠性修复（验收用例 S30-AC-01~17）。只用模拟模型，不联网。"""

import asyncio
import dataclasses
import json
import logging
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.agt.adapters.llm import (
    DeepSeekAgentLlm,
    LlmError,
    Message,
    StepReply,
    Text,
    ToolCall,
)
from app.agt.adapters.llm import mock as agent
from app.agt.models import REF_AGT, REF_RUL, RESERVE, SETTLE, AgtDailyCost, AgtMessage, AgtTurn
from app.agt.schemas import TurnIn
from app.agt.service import hub, ledger, loop, tools, upkeep
from app.agt.service.route import rule_follow_up
from app.core import clock
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.rul.adapters.llm import LlmError as RulError
from app.rul.adapters.llm import mock as rules_llm
from app.rul.models import QaMessage
from app.rul.service import ask as rul_ask
from tests.agt.test_turns import ledger_rows, results, sent_to_model, st, steps, turn
from tests.agt.test_workbench import ask as wb_ask
from tests.agt.test_workbench import new_session
from tests.gam.helpers import CLERK
from tests.rul.helpers import STORM, Setup

__all__ = ["st"]


@pytest.fixture(autouse=True)
def no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop, "RETRY_WAITS", (0.0, 0.0))


async def turns() -> list[AgtTurn]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(AgtTurn).order_by(AgtTurn.started_at)))


async def reserved() -> int:
    async with UnitOfWork() as s:
        return int(await s.scalar(select(func.sum(AgtDailyCost.reserved_micro))) or 0)


def broken(monkeypatch: pytest.MonkeyPatch, name: str, boom: Callable[[], Any]) -> None:
    async def run(ctx: Any, a: Any) -> Any:
        return boom()

    monkeypatch.setitem(tools.TOOLS, name, dataclasses.replace(tools.TOOLS[name], run=run))


# ---------- 对话上下文 ----------


async def test_basic_query_is_remembered(st: Setup):
    """S30-AC-01"""
    await turn("有空桌吗", st.alice, chat_id="c1")
    agent.script = ["好的"]
    await turn("那 8 人桌呢", st.alice, chat_id="c1")
    sent = sent_to_model()
    assert "有空桌吗" in sent and "已用卡片显示:空桌" in sent  # 发送前统一了全半角
    async with UnitOfWork() as s:
        first = (await s.scalars(select(AgtMessage).order_by(AgtMessage.created_at))).first()
    assert first is not None and not any(ch.isdigit() for ch in first.answer_text)


async def test_button_query_is_mentioned(st: Setup):
    """S30-AC-01：点按钮查的不经过后端分流，由页面说明是哪一类。"""
    agent.script = ["好的"]
    await turn("那 8 人桌呢", st.alice, chat_id="c1", last_topic="TABLES")
    assert "刚才点按钮查了：空桌" in sent_to_model()


async def test_rule_follow_up_goes_back_to_rules(st: Setup):
    """S30-AC-02"""
    rules_llm.replies = [STORM, STORM]
    first = await turn("风暴会怎样", st.alice, edition_id=st.edition.id, chat_id="c1")
    assert first.rule
    out = await turn(
        "那如果是 5 级呢，还要弃牌吗",
        st.alice,
        edition_id=st.edition.id,
        rule_session_id=first.rule.session_id,
        chat_id="c1",
    )
    assert out.route == "RULE" and agent.calls == []
    assert "风暴会怎样" in rules_llm.calls[-1][1]


async def test_off_topic_follow_up_falls_back_to_agent(st: Setup):
    """S30-AC-02：规则问答说与规则无关，转给助手；历史里没有规则内容。"""
    rules_llm.replies = [STORM]
    first = await turn("风暴会怎样", st.alice, edition_id=st.edition.id, chat_id="c1")
    assert first.rule
    rules_llm.replies = [{"verdict": "OFF_TOPIC"}]
    agent.script = ["我只能回答店里的事情。"]
    out = await turn(
        "那今天天气呢",
        st.alice,
        edition_id=st.edition.id,
        rule_session_id=first.rule.session_id,
        chat_id="c1",
    )
    assert out.route == "AGENT"
    sent = sent_to_model()
    assert "风暴会怎样" in sent and "已原样显示回答" in sent and first.rule.answer not in sent


async def test_store_question_after_rule_goes_to_agent(st: Setup):
    """S30-AC-03"""
    rules_llm.replies = [STORM]
    first = await turn("风暴会怎样", st.alice, edition_id=st.edition.id, chat_id="c1")
    assert first.rule
    agent.script = ["好的"]
    out = await turn(
        "那我的积分有多少",
        st.alice,
        edition_id=st.edition.id,
        rule_session_id=first.rule.session_id,
        chat_id="c1",
    )
    assert out.route == "AGENT" and len(rules_llm.calls) == 1
    assert rule_follow_up("那如果是 5 级呢") and not rule_follow_up("那有空桌吗")
    assert not rule_follow_up("风暴会怎样")


async def test_other_game_or_new_chat_starts_clean(st: Setup):
    """S30-AC-04"""
    rules_llm.replies = [STORM]
    first = await turn("风暴会怎样", st.alice, edition_id=st.edition.id, chat_id="c1")
    assert first.rule
    agent.script = ["好的", "好的"]
    other = await turn("那 5 级呢，我的积分呢", st.alice, chat_id="c2")
    assert other.route == "AGENT" and "风暴会怎样" not in sent_to_model()
    # 编号相同但没有再选这款桌游：不当成规则追问
    out = await turn("那如果是 5 级呢", st.alice, chat_id="c1")
    assert out.route == "AGENT" and len(rules_llm.calls) == 1
    # 换成另一款：不直接当成上一款的追问
    assert st.alice.user_id
    same = {"text": "那如果是 5 级呢", "rule_session_id": first.rule.session_id, "chat_id": "c1"}
    async with UnitOfWork() as s:
        await s.execute(delete(AgtMessage).where(AgtMessage.route != "RULE"))
    assert await loop._follows_rule(TurnIn(**same, edition_id=st.edition.id), st.alice)
    assert not await loop._follows_rule(TurnIn(**same, edition_id=new_id()), st.alice)


async def test_failed_rule_answer_is_remembered_as_failed(st: Setup):
    """S30-AC-05"""
    rules_llm.replies = [RulError("超时", billable=True)]
    out = await turn("风暴会怎样", st.alice, edition_id=st.edition.id, chat_id="c1")
    assert out.rule and out.rule.result == "ERROR"
    agent.script = ["好的"]
    await turn("那我的积分呢", st.alice, chat_id="c1")
    assert "没有答完" in sent_to_model() and "已原样显示" not in sent_to_model()


async def test_history_expires_and_old_pages_work(st: Setup):
    """S30-AC-17：旧页面不带编号，只看同样没有编号、6 小时内的。"""
    agent.script = ["第一次", "第二次", "第三次"]
    await turn("我的积分有多少", st.alice)
    await turn("那我的预约呢", st.alice)
    assert "我的积分有多少" in sent_to_model()
    async with UnitOfWork() as s:
        for m in await s.scalars(select(AgtMessage)):
            m.created_at -= timedelta(hours=7)
    await turn("那我的徽章呢", st.alice)
    assert "我的积分有多少" not in sent_to_model()


async def test_unfinished_turn_is_remembered(st: Setup):
    """S30-AC-05"""
    agent.script = [LlmError("超时", billable=True), "好的"]
    out = await turn("我的积分有多少", st.alice, chat_id="c1")
    assert out.agent and out.agent.stopped == "ERROR"
    await turn("那我的预约呢", st.alice, chat_id="c1")
    sent = sent_to_model()
    assert "我的积分有多少" in sent and "没有答完" in sent


# ---------- 出错收尾 ----------


async def test_tool_crash_does_not_stop_the_turn(
    st: Setup, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """S30-AC-06"""

    def boom() -> None:
        raise RuntimeError("机密参数")

    broken(monkeypatch, "my_points", boom)
    agent.script = [ToolCall("c", "my_points", {}), "这一项暂时查不到。", "好的"]
    with caplog.at_level(logging.INFO):
        out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped is None
    assert "这一项暂时查不到" in results(1)[0].content and "机密参数" not in results(1)[0].content
    assert [(x.outcome, x.reason_code) for x in await steps() if x.kind == "TOOL"] == [
        ("ERROR", "INTERNAL")
    ]
    assert "RuntimeError" in caplog.text
    assert "机密参数" not in caplog.text and "我的积分有多少" not in caplog.text
    assert (await turn("我的预约", st.alice)).route == "AGENT"


async def test_tool_timeout_is_a_tool_error(st: Setup, monkeypatch: pytest.MonkeyPatch):
    """S30-AC-06：工具自己超时，不算整轮超时。"""

    def boom() -> None:
        raise TimeoutError

    broken(monkeypatch, "my_points", boom)
    agent.script = [ToolCall("c", "my_points", {}), "好的"]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped is None and out.agent.text == "好的"


async def test_crash_outside_the_loop_frees_the_user(st: Setup, monkeypatch: pytest.MonkeyPatch):
    """S30-AC-07"""
    real = loop.intro

    async def boom(*a: Any) -> str:
        raise RuntimeError("x")

    monkeypatch.setattr(loop, "intro", boom)
    with pytest.raises(RuntimeError):
        await turn("我的积分有多少", st.alice)
    (t,) = await turns()
    assert (t.status, t.stop_reason) == ("FAILED", "INTERNAL") and t.finished_at
    monkeypatch.setattr(loop, "intro", real)
    agent.script = ["好的"]
    assert (await turn("我的积分有多少", st.alice)).route == "AGENT"


async def test_cancelled_request_is_closed(st: Setup):
    """S30-AC-07：连接断开时正在调用模型，按预留值结算。"""
    started = asyncio.Event()

    async def hang() -> None:
        started.set()
        await asyncio.sleep(60)

    agent.on_call = hang
    job = asyncio.create_task(turn("我的积分有多少", st.alice))
    await started.wait()
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    (t,) = await turns()
    assert (t.status, t.stop_reason) == ("FAILED", "CANCELLED")
    held, settled = await ledger_rows(REF_AGT)
    assert settled.amount_micro == held.amount_micro and await reserved() == 0


async def test_rule_crash_leaves_no_reservation(st: Setup, monkeypatch: pytest.MonkeyPatch):
    """S30-AC-07：规则问答中途出错。"""

    async def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("x")

    monkeypatch.setattr(rul_ask, "_run", boom)
    with pytest.raises(RuntimeError):
        await turn("风暴会怎样", st.alice, edition_id=st.edition.id)
    assert (await turns())[0].status == "FAILED" and await reserved() == 0
    assert [r.entry for r in await ledger_rows(REF_RUL)] == [RESERVE, SETTLE]
    async with UnitOfWork() as s:
        msg = (await s.scalars(select(QaMessage))).one()
    assert msg.status == "FAILED" and msg.result == "ERROR"


async def test_sweep_and_abort_settle_once(st: Setup):
    """S30-AC-08：收尾、清理和正常结算同时处理同一笔，只记一次。"""
    gate, started = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        started.set()
        await gate.wait()

    agent.on_call = hold
    agent.script = ["好的"]
    job = asyncio.create_task(turn("我的积分有多少", st.alice))
    await started.wait()
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
        t.started_at = clock.now() - timedelta(minutes=10)
    (held,) = await ledger_rows(REF_AGT)

    async def sweep() -> None:
        async with UnitOfWork() as s:
            await upkeep.sweep(s)

    async def settle(amount: int) -> None:
        async with UnitOfWork() as s:
            await ledger.settle(s, ref_type=REF_AGT, ref_id=held.ref_id, actual=amount)

    await asyncio.gather(sweep(), settle(5), settle(7))
    gate.set()
    await job
    rows = await ledger_rows(REF_AGT)
    assert [r.entry for r in rows].count(SETTLE) == 1 and await reserved() == 0
    (t,) = await turns()
    assert (t.status, t.stop_reason) == ("FAILED", "INTERRUPTED")  # 晚到的收尾不改回来


async def test_abort_and_sweep_together(st: Setup):
    """S30-AC-08：连接断开的收尾和定时清理撞在一起。"""
    started = asyncio.Event()

    async def hang() -> None:
        started.set()
        await asyncio.sleep(60)

    agent.on_call = hang
    job = asyncio.create_task(turn("我的积分有多少", st.alice))
    await started.wait()
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
        t.started_at = clock.now() - timedelta(minutes=10)

    async def sweep() -> None:
        async with UnitOfWork() as s:
            await upkeep.sweep(s)

    job.cancel()
    await asyncio.gather(job, sweep(), sweep(), return_exceptions=True)
    held, settled = await ledger_rows(REF_AGT)
    (t,) = await turns()
    assert t.status == "FAILED" and await reserved() == 0
    assert t.cost_micro == settled.amount_micro == held.amount_micro


async def test_time_out_during_settlement_keeps_actual_cost(
    st: Setup, monkeypatch: pytest.MonkeyPatch
):
    """S30-AC-07：整轮时间恰好在结算途中用完，仍按实际用量结算。"""
    real, real_settings = ledger.settle, loop.get_settings

    async def slow(session: Any, **kw: Any) -> int:
        done = await real(session, **kw)
        await asyncio.sleep(0.8)
        return done

    async def quick(session: Any) -> Any:
        return (await real_settings(session)).model_copy(update={"turn_seconds": 0.5})

    monkeypatch.setattr(ledger, "settle", slow)
    monkeypatch.setattr(loop, "get_settings", quick)
    agent.script = ["好的"]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "TIME"
    held, settled = await ledger_rows(REF_AGT)
    assert 0 < settled.amount_micro < held.amount_micro and await reserved() == 0
    assert (await turns())[0].cost_micro == settled.amount_micro


async def test_cancelled_workbench_turn_is_failed(st: Setup):
    """S30-AC-07：工作台的任务被取消，但不是店长点的停止。"""
    started = asyncio.Event()

    async def hang() -> None:
        started.set()
        await asyncio.sleep(60)

    agent.on_call = hang
    sid = await new_session()
    job = asyncio.create_task(wb_ask(sid, "看一下今天的情况"))
    await started.wait()
    (t,) = await turns()
    live = hub.get(t.id)
    assert live is not None and live.task is not None
    live.task.cancel()
    await asyncio.gather(job, return_exceptions=True)
    (t,) = await turns()
    assert (t.status, t.stop_reason) == ("FAILED", "CANCELLED") and await reserved() == 0


# ---------- 个人信息 ----------


async def test_personal_data_never_reaches_model_or_history(st: Setup):
    """S30-AC-09"""
    agent.script = ["好的", "好的"]
    text = "我的手机 13800001111，身份证 110101199001011234，邮箱 a.b@example.com，帮我订个桌"
    await turn(text, st.alice, chat_id="c1")
    await turn("那我的预约呢", st.alice, chat_id="c1")
    async with UnitOfWork() as s:
        saved = " ".join(await s.scalars(select(AgtMessage.question)))
    for call in (0, 1):
        sent = sent_to_model(call)
        for secret in ("13800001111", "110101199001011234", "a.b@example.com"):
            assert secret not in sent and secret not in saved
    assert "帮我订个桌" in sent_to_model(0)


async def test_old_history_is_cleaned_before_sending(st: Setup):
    """S30-AC-09：修复前存下的历史。"""
    agent.script = ["好的", "好的"]
    await turn("我的积分有多少", st.alice)
    async with UnitOfWork() as s:
        (await s.scalars(select(AgtMessage))).one().question = "我是 13800001111"
    await turn("那我的预约呢", st.alice)
    assert "13800001111" not in sent_to_model()


async def test_workbench_text_is_sent_as_is(st: Setup):
    """S30-AC-10"""
    agent.script = ["好的"]
    await wb_ask(await new_session(), "采购单 20261224001，卡坦岛 2 盒，电话 13800001111")
    sent = sent_to_model()
    assert "20261224001" in sent and "13800001111" in sent


# ---------- 参数错误 ----------


@pytest.mark.parametrize(
    ("args", "where", "secret"),
    [
        ({"players": "四个人"}, "players", "四个人"),
        ({"players": 999}, "players", "999"),
        ({"user_id": "u-123"}, "user_id：不接受这个参数", "u-123"),
        ({"__invalid__": True}, "不是完整的 JSON", "__invalid__"),
    ],
)
async def test_bad_args_are_explained(st: Setup, args: dict[str, Any], where: str, secret: str):
    """S30-AC-11"""
    agent.script = [
        ToolCall("c", "pick_games", args),
        ToolCall("d", "pick_games", {"players": 4}),
        "好的",
    ]
    out = await turn("我的朋友四个人玩什么，有空桌吗", st.alice)
    body = json.loads(results(1)[0].content)
    assert body["error"] == "BAD_ARGS" and any(where in p for p in body["problems"])
    assert secret not in results(1)[0].content
    assert out.agent and len(out.agent.cards) == 1  # 改正后执行了


async def test_missing_argument_is_named(st: Setup):
    """S30-AC-11"""
    agent.script = [ToolCall("c", "game_info", {}), "好的"]
    await turn("我的问题，有空桌吗", st.alice)
    assert json.loads(results()[0].content)["problems"] == ["name：必填，没有填"]


async def test_denied_tool_says_nothing_more(st: Setup):
    """S30-AC-12"""
    agent.script = [
        [ToolCall("c", "table_board", {"x": 1}), ToolCall("d", "no_such_tool", {})],
        "好的",
    ]
    await turn("桌况怎么样", st.alice)
    a, b = results()
    assert a.content == b.content and "problems" not in a.content


# ---------- 截断、重试 ----------


def cut(*blocks: Text | ToolCall, finish: Any = "LENGTH") -> StepReply:
    return StepReply(blocks, 1000, 0, 100, finish)


async def test_truncated_answer_is_marked(st: Setup):
    """S30-AC-13"""
    agent.script = [cut(Text("本周收入 12"))]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "LENGTH"
    assert out.agent.text.split("\n") == ["本周收入 12", "回答没有写完，可以分开问。"]
    (t,) = await turns()
    assert (t.status, t.stop_reason) == ("STOPPED", "LENGTH")


async def test_truncated_tool_calls_are_not_run(st: Setup):
    """S30-AC-14"""
    agent.script = [
        cut(ToolCall("a", "opening_hours", {}), ToolCall("b", "prices", {})),
        "好的",
    ]
    out = await turn("几点关门，多少钱", st.alice)
    assert out.agent and out.agent.cards == [] and out.agent.stopped is None
    assert [json.loads(r.content)["error"] for r in results()] == ["TRUNCATED"] * 2


async def test_busy_is_retried_with_one_reservation(st: Setup):
    """S30-AC-15"""
    busy = LlmError("429", billable=False, retry=True)
    agent.script = [busy, busy, "好的"]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.text == "好的" and len(agent.calls) == 3
    assert [r.entry for r in await ledger_rows(REF_AGT)] == [RESERVE, SETTLE]

    agent.script = [busy, busy, busy, "不会用到"]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "ERROR" and len(agent.calls) == 6
    assert (await ledger_rows(REF_AGT))[-1].amount_micro == 0


async def test_time_out_while_waiting_to_retry_costs_nothing(
    st: Setup, monkeypatch: pytest.MonkeyPatch
):
    """S30-AC-15：等待重试时整轮时间到了，没有费用。"""
    monkeypatch.setattr(loop, "RETRY_WAITS", (30.0,))
    real = loop.get_settings

    async def quick(session: Any) -> Any:
        return (await real(session)).model_copy(update={"turn_seconds": 0.3})

    monkeypatch.setattr(loop, "get_settings", quick)
    agent.script = [LlmError("429", billable=False, retry=True)]
    out = await turn("几点关门，桌况如何", CLERK)
    assert out.agent and out.agent.stopped == "TIME"
    assert (await ledger_rows(REF_AGT))[-1].amount_micro == 0


async def test_timeout_is_not_retried(st: Setup):
    """S30-AC-16"""
    agent.script = [LlmError("超时", billable=True), "不会用到"]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "ERROR" and len(agent.calls) == 1
    held, settled = await ledger_rows(REF_AGT)
    assert settled.amount_micro == held.amount_micro


async def test_blocked_reply_costs_actual_usage(st: Setup):
    """S30-AC-16：被服务商拦截，按实际用量结算。"""
    agent.script = [cut(Text("半句"), finish="BLOCKED")]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "ERROR" and "半句" not in out.agent.text
    held, settled = await ledger_rows(REF_AGT)
    assert 0 < settled.amount_micro < held.amount_micro


def reply(finish: str | None) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": "好"}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 2},
    }


ASK = [Message("user", (Text("x"),))]


async def test_adapter_reports_finish_and_retry(monkeypatch: pytest.MonkeyPatch):
    """S30-AC-13、15"""
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "test-key")
    for raw, want in (
        ("stop", "STOP"),
        ("tool_calls", "STOP"),
        (None, "STOP"),
        ("length", "LENGTH"),
        ("content_filter", "BLOCKED"),
        ("insufficient_system_resource", "BLOCKED"),
    ):
        body = reply(raw)
        llm = DeepSeekAgentLlm(httpx.MockTransport(lambda r, b=body: httpx.Response(200, json=b)))
        assert (await llm.step("s", ASK, [])).finish == want
    for status, retry in ((429, True), (503, True), (402, False), (500, False)):
        llm = DeepSeekAgentLlm(httpx.MockTransport(lambda r, s=status: httpx.Response(s, json={})))
        with pytest.raises(LlmError) as e:
            await llm.step("s", ASK, [])
        assert (e.value.retry, e.value.billable) == (retry, False)


async def test_stream_reports_length_and_break(monkeypatch: pytest.MonkeyPatch):
    """S30-AC-13、16：逐字输出。"""
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "test-key")
    first = {"choices": [{"delta": {"content": "半句"}}]}
    last = {"choices": [{"delta": {}, "finish_reason": "length"}], "usage": reply(None)["usage"]}
    body = "".join(f"data: {json.dumps(x)}\n\n" for x in (first, last)) + "data: [DONE]\n\n"
    seen: list[str] = []

    async def on_text(t: str) -> None:
        seen.append(t)

    llm = DeepSeekAgentLlm(httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    got = await llm.step("s", ASK, [], on_text=on_text)
    assert got.finish == "LENGTH" and seen == ["半句"]

    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield f"data: {json.dumps(first)}\n\n".encode()
            raise httpx.ReadError("断开")

    llm = DeepSeekAgentLlm(httpx.MockTransport(lambda r: httpx.Response(200, stream=Broken())))
    with pytest.raises(LlmError) as e:
        await llm.step("s", ASK, [], on_text=on_text)
    assert e.value.billable and not e.value.retry
