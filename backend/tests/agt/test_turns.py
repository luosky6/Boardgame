"""S27a 门店助手：分流、循环、工具、费用、运行记录（验收用例 S27a-AC-01~14）。

只用模拟模型（app.agt.adapters.llm.mock 按脚本返回），不联网。
"""

import asyncio
import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from app.agt.adapters.llm import LlmError, ToolCall, ToolResult
from app.agt.adapters.llm import mock as agent
from app.agt.models import (
    REF_AGT,
    REF_RUL,
    RESERVE,
    SETTLE,
    STORE_KEY,
    AgtCostLedger,
    AgtDailyCost,
    AgtMessage,
    AgtStep,
    AgtTurn,
)
from app.agt.schemas import AgtSettings, TurnIn, TurnOut
from app.agt.service import jobs, ledger, loop, tools, upkeep
from app.agt.service import settings as agt_settings
from app.agt.service.route import about_store, language_of, wants_agent
from app.agt.service.subject import subject_of
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.models import AuditLog
from app.rul.adapters.llm import LlmError as RulError
from app.rul.adapters.llm import mock as rules_llm
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import STORM, Setup, ask, configure, setup
from tests.ses.helpers import customer, error

NET = "10.0.0.1"


async def turn(
    text: str,
    by: Principal | None,
    *,
    key: str | None = None,
    **kw: Any,
) -> TurnOut:
    return await loop.turn(TurnIn(text=text, **kw), by, network=NET, key=key or str(new_id()))


async def agt_config(**kw: Any) -> None:
    async with UnitOfWork() as s:
        await agt_settings.put_settings(s, AgtSettings(**kw), actor=MANAGER)


async def steps() -> list[AgtStep]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(AgtStep).order_by(AgtStep.seq)))


async def ledger_rows(ref_type: str | None = None) -> list[AgtCostLedger]:
    async with UnitOfWork() as s:
        q = select(AgtCostLedger).order_by(AgtCostLedger.created_at)
        if ref_type:
            q = q.where(AgtCostLedger.ref_type == ref_type)
        return list(await s.scalars(q))


def sent_to_model(call: int = -1) -> str:
    system, messages, specs = agent.calls[call]
    return system + json.dumps(
        [[b.__dict__ for b in m.blocks] for m in messages], ensure_ascii=False, default=str
    )


def results(call: int = -1) -> list[ToolResult]:
    _, messages, _ = agent.calls[call]
    return [b for m in messages for b in m.blocks if isinstance(b, ToolResult)]


@pytest.fixture
async def st() -> Setup:
    out = await setup()
    agent.reset()
    return out


# ---------- 分流 ----------


def test_facility_words_do_not_catch_rules():
    """S31：学规则途中问店里的事能分出来；规则里的"赚""充电"等不受影响。"""
    for q in (
        "WiFi密码是多少",
        "有空调吗",
        "上个月赚了多少",
        "谁今天上班",
        "哪里能充电",
        "停车费多少",
    ):
        assert about_store(q), q
    rules = ("怎么赚钱", "这张牌能赚多少金币", "赚到的钱怎么算", "机器人怎么充电")
    for q in (*rules, "工人上班后能收回吗", "停车场格子有什么用"):
        assert not about_store(q) and not wants_agent(q), q


def test_route_words():
    assert wants_agent("我的预约是几点")
    assert wants_agent("4 个人有空桌吗，多少钱")
    assert wants_agent("卡坦岛在哪")
    assert not wants_agent("有空桌吗")
    assert not wants_agent("几点关门")
    assert not wants_agent("有没有适合 4 个人的桌游？")
    # 真实模型测试发现的几类（基础查询只会答一半）
    assert wants_agent("那8人桌呢，今晚12点后还能来吗")
    assert wants_agent("两个人想玩烧脑一点的，店里有什么推荐，现在能直接来吗")
    assert wants_agent("Do you have Splendor? How many players?")
    assert not wants_agent("Splendor 几个人玩")
    assert wants_agent("今空いているテーブルは？")
    # S27b：要办事的交给助手出卡片；推荐类仍是基础查询
    assert wants_agent("明天晚上7点我们4个人，帮我订个桌")
    assert wants_agent("把璀璨宝石加到我的想玩清单")
    assert wants_agent("桌子有点乱，叫人来收拾一下")
    assert not wants_agent("帮我选桌游")
    # S27c：经营分析
    assert wants_agent("哪些桌游该补货")
    assert wants_agent("这周生意怎么样")
    assert [language_of(t) for t in ("有空桌吗", "Any free tables?", "空いてますか")] == [
        "zh",
        "en",
        "ja",
    ]


async def test_basic_query_skips_model(st: Setup):
    """AC-02"""
    for who in (st.alice, None, CLERK):
        out = await turn("有空桌吗", who, visitor="v1")
        assert out.route == "BASIC" and out.basic and out.basic.kind == "TABLES"
    assert agent.calls == [] and rules_llm.calls == []


async def test_single_rule_question_goes_to_rules(st: Setup):
    """AC-03：选了桌游的规则问题走 S24a 原流程，不进循环。"""
    rules_llm.replies = [STORM]
    out = await turn("风暴会怎样", st.alice, edition_id=st.edition.id)
    assert out.route == "RULE" and out.rule and out.rule.result == "ANSWERED"
    assert agent.calls == [] and len(rules_llm.calls) == 1


async def test_teaching_request_skips_every_model(st: Setup):
    """S31：选了桌游后说"开始初次教学"，直接给教学，不调用任何模型；没选桌游时照旧分流。"""
    for q in ("开始初次教学", "完整教学一遍", "新手教程"):
        out = await turn(q, st.alice, edition_id=st.edition.id)
        assert out.route == "RULE" and out.rule and out.rule.result == "TEACH"
    assert agent.calls == [] and rules_llm.calls == []


async def test_off_topic_rule_question_falls_through_to_agent(st: Setup):
    rules_llm.replies = [{"verdict": "OFF_TOPIC"}]
    agent.script = ["我只能回答店里的事情。"]
    out = await turn("今天天气怎么样", st.alice, edition_id=st.edition.id)
    assert out.route == "AGENT" and len(agent.calls) == 1


# ---------- 循环 ----------


async def test_agent_calls_tools_then_answers(st: Setup):
    """AC-01"""
    agent.script = [
        ToolCall("c1", "free_tables", {}),
        ToolCall("c2", "prices", {}),
        "现在有空桌，价格见上面。",
    ]
    out = await turn("4 个人有空桌吗，多少钱", st.alice)
    assert out.route == "AGENT" and out.agent is not None
    assert [c.basic.kind for c in out.agent.cards if c.basic] == ["TABLES", "PRICES"]
    assert out.agent.text == "现在有空桌，价格见上面。" and out.agent.stopped is None
    got = await steps()
    assert [(s.kind, s.tool, s.outcome) for s in got] == [
        ("MODEL", None, "OK"),
        ("TOOL", "free_tables", "OK"),
        ("MODEL", None, "OK"),
        ("TOOL", "prices", "OK"),
        ("MODEL", None, "OK"),
    ]
    rows = await ledger_rows(REF_AGT)
    assert [r.entry for r in rows].count(RESERVE) == 3 and [r.entry for r in rows].count(
        SETTLE
    ) == 3
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
    assert t.status == "DONE" and t.steps == 3 and t.cost_micro > 0
    assert t.cost_micro == sum(r.amount_micro for r in rows if r.entry == SETTLE)


async def test_customer_cannot_use_staff_tool(st: Setup):
    """AC-04：工具清单里没有；模型硬要调用也不执行。"""
    agent.script = [ToolCall("c1", "table_board", {}), "好的"]
    out = await turn("桌况怎么样", st.alice)
    offered = {t.name for t in agent.calls[0][2]}
    assert "table_board" not in offered and "my_play" in offered
    assert out.agent and out.agent.cards == []
    (r,) = results()
    assert r.is_error and "NO_SUCH_TOOL" in r.content and "T001" not in r.content
    assert [(s.tool, s.outcome) for s in await steps() if s.kind == "TOOL"] == [
        ("table_board", "DENIED")
    ]


async def test_my_tools_take_no_user_id(st: Setup):
    """AC-05：带别人的用户编号就是参数不合法，不执行。"""
    bob = await customer("bob")
    agent.script = [ToolCall("c1", "my_points", {"user_id": str(bob.user_id)}), "好的"]
    out = await turn("我的积分", st.alice)
    assert out.agent and out.agent.cards == []
    assert [(s.tool, s.outcome) for s in await steps() if s.kind == "TOOL"] == [
        ("my_points", "INVALID")
    ]
    agent.script = [ToolCall("c1", "my_points", {}), "好的"]
    out = await turn("我的积分", st.alice)
    assert out.agent and [c.kind for c in out.agent.cards] == ["MY_POINTS"]


async def test_stops_at_step_limit(st: Setup):
    """AC-06"""
    agent.script = [ToolCall(f"c{i}", "opening_hours", {}) for i in range(20)]
    out = await turn("几点关门，桌况如何", CLERK)
    assert out.agent and out.agent.stopped == "STEPS"
    assert len(agent.calls) == 6 and len(out.agent.cards) == 6
    assert "步骤太多" in out.agent.text
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
    assert t.status == "STOPPED" and t.stop_reason == "STEPS"


async def test_time_limit_keeps_cards(st: Setup, monkeypatch: pytest.MonkeyPatch):
    real = loop.get_settings

    async def quick(session: Any) -> AgtSettings:
        return (await real(session)).model_copy(update={"turn_seconds": 0.3})

    monkeypatch.setattr(loop, "get_settings", quick)
    agent.script = [ToolCall("c1", "opening_hours", {})]

    async def slow() -> None:
        if len(agent.calls) > 1:
            await asyncio.sleep(5)

    agent.on_call = slow
    out = await turn("几点关门，桌况如何", CLERK)
    assert out.agent and out.agent.stopped == "TIME" and len(out.agent.cards) == 1
    rows = await ledger_rows(REF_AGT)
    held = [r for r in rows if r.entry == RESERVE]
    settled = [r for r in rows if r.entry == SETTLE]
    assert len(held) == len(settled) == 2
    # 被取消的那一步按预留值结算
    assert settled[-1].amount_micro == held[-1].amount_micro


async def test_model_error_settles_and_stops(st: Setup):
    agent.script = [LlmError("超时", billable=True)]
    out = await turn("我的积分有多少", st.alice)
    assert out.agent and out.agent.stopped == "ERROR"
    held, settled = await ledger_rows(REF_AGT)
    assert settled.amount_micro == held.amount_micro
    agent.script = [LlmError("402", billable=False)]
    await turn("我的积分有多少", st.alice)
    assert (await ledger_rows(REF_AGT))[-1].amount_micro == 0


# ---------- 费用 ----------


async def test_customer_daily_limit(st: Setup):
    """AC-07"""
    await agt_config(customer_daily_micro=0)
    out = await turn("我的积分有多少", st.alice)
    assert out.route == "LIMIT" and agent.calls == []
    out = await turn("有空桌吗", st.alice)
    assert out.route == "BASIC"


async def test_turn_limit_stops_loop(st: Setup):
    await agt_config(customer_turn_micro=5000)
    agent.script = [ToolCall(f"c{i}", "opening_hours", {}) for i in range(5)]
    out = await turn("几点关门，有空桌吗", st.alice)
    assert out.agent and out.agent.stopped == "BUDGET" and agent.calls == []
    assert [s.reason_code for s in await steps()] == ["BUDGET_TURN"]


async def test_manager_has_no_daily_limit(st: Setup):
    """AC-08"""
    await agt_config(customer_daily_micro=0, staff_daily_micro=0, store_daily_micro=0)
    agent.script = ["好的"]
    out = await turn("桌况怎么样", MANAGER)
    assert out.route == "AGENT" and len(agent.calls) == 1
    out = await turn("桌况怎么样", CLERK)
    assert out.route == "LIMIT"
    async with UnitOfWork() as s:
        store = await s.get(
            AgtDailyCost, (current_store_id(), (await ledger_rows())[0].business_day, STORE_KEY)
        )
    assert store is None or store.settled_micro == 0  # 店长不计入全店上限


async def test_rule_tool_matches_direct_answer(st: Setup):
    """AC-09"""
    rules_llm.replies = [STORM]
    direct = await ask(st, "风暴会怎样")
    agent.script = [ToolCall("c1", "rules_answer", {"question": "风暴会怎样"}), "规则见上。"]
    rules_llm.replies = [STORM]
    out = await turn("我的计时多久了，还有风暴会怎样", st.alice, edition_id=st.edition.id)
    assert out.agent
    (card,) = [c for c in out.agent.cards if c.kind == "RULE"]
    assert card.rule and card.rule.answer == direct.answer and card.rule.cites == direct.cites
    (r,) = results()
    assert direct.answer not in r.content and "原样展示" in r.content


async def test_rule_only_turn_drops_filler(st: Setup):
    """只问规则时不显示"规则回答已显示"这类话；还问了别的、或用过别的工具时保留。"""
    rule = ToolCall("c1", "rules_answer", {"question": "风暴会怎样"})
    for text, script, kept in (
        ("那风暴要多少钱", [rule, "规则回答已显示在上方。"], ""),
        ("风暴会怎样，你叫什么名字，是谁做的呢", [rule, "我是门店助手。"], "我是门店助手。"),
        ("那风暴要多少钱", [[rule, ToolCall("c2", "my_points", {})], "没有积分。"], "没有积分。"),
    ):
        rules_llm.replies = [STORM]
        agent.script = list(script)
        out = await turn(text, st.alice, edition_id=st.edition.id)
        assert out.agent and "RULE" in [c.kind for c in out.agent.cards]
        assert out.agent.text == kept


async def test_not_free_form_lists_topics(st: Setup):
    """AC-10：没入桌的顾客、没登录的访客，店长没打开自由提问。"""
    bob = await customer("bob")
    for who in (bob, None):
        out = await turn("给我讲个笑话", who, visitor="v1")
        assert out.route == "LIST" and out.basic and out.basic.kind == "UNKNOWN"
    assert agent.calls == []
    await agt_config(visitor_free_form=True)
    agent.script = ["我是门店助手。"]
    out = await turn("给我讲个笑话", bob)
    assert out.route == "AGENT"
    assert "my_play" not in {t.name for t in agent.calls[0][2]}
    # 店长打开后，没登录的访客仍然不能（open-questions 169）
    out = await turn("给我讲个笑话", None, visitor="v1")
    assert out.route == "LIST" and len(agent.calls) == 1
    home = await loop.home(None, network=NET, visitor="v1")
    assert home.free_form is False


async def test_runs_have_no_text_or_ids(st: Setup):
    """AC-11"""
    agent.script = [ToolCall("c1", "my_points", {}), "你有积分。"]
    await turn("我的积分还有多少", st.alice)
    async with client(MANAGER) as c:
        r = await c.get("/api/v1/agt/runs")
    assert r.status_code == 200
    body = r.json()
    (row,) = body["rows"]
    assert row["steps"] == 2 and row["tools"] == ["my_points"] and row["cost_micro"] > 0
    assert row["subject_kind"] == "SEATED" and row["status"] == "DONE"
    assert [c["subject_kind"] for c in body["costs"]] == ["SEATED"]
    text = r.text
    for secret in ("积分还有多少", "你有积分", str(st.alice.user_id)):
        assert secret not in text
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
    assert str(st.alice.user_id) not in t.subject_key


async def test_rules_cost_goes_to_agt_ledger(st: Setup):
    """AC-12：每次模型调用只有一条预留和一条结算；失败也一样。"""
    rules_llm.replies = [STORM]
    a = await ask(st, "风暴会怎样")
    rules_llm.replies = [RulError("超时", billable=True)]
    b = await ask(st, "停靠费多少")
    rows = await ledger_rows(REF_RUL)
    for msg in (a, b):
        mine = [r.entry for r in rows if r.ref_id == msg.id]
        assert sorted(mine) == [RESERVE, SETTLE]
    async with UnitOfWork() as s:
        mine = await s.get(
            AgtDailyCost, (current_store_id(), rows[0].business_day, rows[0].subject_key)
        )
    assert mine is not None and mine.subject_kind == "SEATED" and mine.reserved_micro == 0
    await configure(per_user_10min=2)
    assert (await error(ask(st, "风暴后退几格"))).code == "RUL_TOO_MANY"


async def test_settings_take_effect_and_audit(st: Setup):
    """AC-13"""
    async with client(MANAGER) as c:
        r = await c.put(
            "/api/v1/agt/settings",
            json=AgtSettings(disabled_tools=["free_tables"]).model_dump(mode="json"),
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 200
        assert (await c.get("/api/v1/agt/settings")).json()["disabled_tools"] == ["free_tables"]
    async with client(CLERK) as c:
        assert (await c.get("/api/v1/agt/settings")).status_code == 403
    agent.script = [ToolCall("c1", "free_tables", {}), "好的"]
    await turn("几点关门，有空桌吗", st.alice)
    assert "free_tables" not in {t.name for t in agent.calls[0][2]}
    assert [s.outcome for s in await steps() if s.kind == "TOOL"] == ["DENIED"]
    async with UnitOfWork() as s:
        n = await s.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "agt.settings")
        )
    assert n == 1


async def test_no_personal_data_to_model(st: Setup):
    """AC-14：工具自己挑字段，另有统一过滤。"""
    agent.script = [
        ToolCall("c1", "my_points", {}),
        ToolCall("c2", "my_reservations", {}),
        "好的",
    ]
    await turn("我的积分和预约", st.alice)
    sent = sent_to_model()
    for secret in (str(st.alice.user_id), "alice", "invite_code"):
        assert secret not in sent
    dirty = {"a": [{"user_id": 1, "nickname": "x", "phone": "1", "ok": 2}], "member_no": "m"}
    assert tools.scrub(dirty) == {"a": [{"ok": 2}]}


# ---------- 并发、幂等、对话 ----------


async def test_same_key_replays_and_busy(st: Setup):
    agent.script = ["第一次"]
    first = await turn("我的积分有多少", st.alice, key="k")
    again = await turn("我的积分有多少", st.alice, key="k")
    assert again == first and len(agent.calls) == 1

    gate = asyncio.Event()

    async def wait() -> None:
        await gate.wait()

    agent.reset()
    agent.on_call = wait
    a = asyncio.create_task(turn("我的积分有多少", st.alice))
    await asyncio.sleep(0.3)
    assert (await error(turn("我的预约呢", st.alice))).code == "AGT_BUSY"
    gate.set()
    assert (await a).route == "AGENT"


async def test_history_and_user_deletion(st: Setup):
    agent.script = ["你有 10 分。"]
    await turn("我的积分有多少", st.alice)
    agent.script = ["好的"]
    await turn("那我的预约呢", st.alice)
    sent = sent_to_model()
    assert "我的积分有多少" in sent and "你有 10 分。" in sent
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(AgtMessage)) == 2
        assert st.alice.user_id is not None
        await upkeep.delete_user(s, st.alice.user_id)
        assert await s.scalar(select(func.count()).select_from(AgtMessage)) == 0


async def test_sweep_settles_interrupted_turn(st: Setup):
    agent.script = ["好的"]
    await turn("我的积分有多少", st.alice)
    async with UnitOfWork() as s:
        old = (await s.scalars(select(AgtTurn))).one()
        stuck = AgtTurn(
            id=new_id(),
            store_id=old.store_id,
            subject_kind=old.subject_kind,
            subject_key=old.subject_key,
            business_day=old.business_day,
            idempotency_key="stuck",
            route="AGENT",
            status="RUNNING",
            started_at=clock.now() - timedelta(minutes=10),
        )
        s.add(stuck)
        await s.flush()
        who = await subject_of(s, st.alice)
        token = ledger.current_turn.set(ledger.TurnBudget(stuck.id, 10**9))
        try:
            await ledger.reserve(
                s, who, ref_type=REF_AGT, ref_id=uuid.uuid4(), amount=777, day=old.business_day
            )
        finally:
            ledger.current_turn.reset(token)
    async with UnitOfWork() as s:
        assert await upkeep.sweep(s) == 1
    async with UnitOfWork() as s:
        got = await s.get(AgtTurn, stuck.id)
        assert got is not None and got.status == "FAILED"
        mine = await s.get(AgtDailyCost, (old.store_id, old.business_day, old.subject_key))
        assert mine is not None and mine.reserved_micro == 0
    assert (await ledger_rows(REF_AGT))[-1].amount_micro == 777


async def test_ledger_is_append_only(st: Setup):
    agent.script = ["好的"]
    await turn("我的积分有多少", st.alice)
    with pytest.raises(Exception, match="permission denied|append-only|只追加"):
        async with UnitOfWork() as s:
            row = (await s.scalars(select(AgtCostLedger).limit(1))).one()
            row.amount_micro = 1


async def test_home_and_api(st: Setup):
    async with client(st.alice) as c:
        assert (await c.get("/api/v1/agt/home")).json() == {"free_form": True, "exhausted": False}
        r = await c.post(
            "/api/v1/agt/turns", json={"text": "有空桌吗"}, headers={"Idempotency-Key": "a1"}
        )
        assert r.status_code == 200 and r.json()["route"] == "BASIC"
        r = await c.post("/api/v1/agt/turns", json={"text": "有空桌吗"})
        assert r.status_code == 400
    async with client(None) as c:
        assert (await c.get("/api/v1/agt/home")).json()["free_form"] is False


async def test_every_tool_hides_personal_fields(st: Setup):
    """AC-14：逐个执行全部工具，交给模型的结果里没有个人信息字段和本人编号。"""
    rules_llm.replies = [STORM]
    agent.script = []
    async with UnitOfWork() as s:
        alice = await subject_of(s, st.alice)
        clerk = await subject_of(s, MANAGER)
    args = {
        "game_info": {"name": "星港商人"},
        "game_whereabouts": {"name": "星港商人"},
        "rules_answer": {"question": "风暴会怎样"},
        "propose_wish": {"name": "星港商人"},
        "propose_open_game": {"name": "星港商人"},
        "propose_claim_ticket": {"table": "T001"},
        "propose_reshelve": {"copies": ["X"]},
        # S27d 工作台
        "read_config": {"target": "rul.basic"},
        "propose_config": {"target": "rul.basic", "changes": {"pick_count": 4}},
        "propose_pricing_draft": {"name": "草稿", "config": {}},
        "propose_assign_ticket": {"table": "T001", "staff": "某人"},
        "propose_complete_ticket": {"table": "T001"},
        "propose_dismiss_exception": {"exception": str(new_id()), "reason": "测试原因"},
        "open_page": {"page": "FINANCE"},
        "start_job": {"kind": "MONTH_SUMMARY", "month": "2026-11"},
        "read_file": {"name": "x.csv"},
        "propose_purchase": {"items": [{"name": "测试采购"}]},
        "search_rules": {"query": "星港商人 规则书"},
        "read_rule_page": {"url": "https://publisher.example.com/catan/faq"},
        "propose_rule_sources": {
            "name": "星港商人",
            "sources": [
                {
                    "url": "https://publisher.example.com/catan/rulebook-zh.pdf",
                    "kind": "RULEBOOK",
                    "name": "规则书",
                    "publisher": "示例出版社",
                    "language": "中文",
                    "basis": "官网",
                }
            ],
        },
        "list_rule_sources": {"name": "星港商人"},
        "propose_rule_kb": {"name": "星港商人"},
    }
    for name, tool in tools.TOOLS.items():
        who = alice if tool.allowed(alice) else clerk
        ctx = tools.Ctx(
            who=who,
            network=NET,
            visitor="",
            turn_id=new_id(),
            edition_id=st.edition.id,
            session_id=new_id() if tool.workbench else None,
        )
        got = await tools.call(ctx, name, args.get(name, {}), [])
        assert got.result is not None, name
        dumped = json.dumps(got.result.for_model, ensure_ascii=False, default=str)
        assert str(st.alice.user_id) not in dumped, name
        for key in tools.PERSONAL_KEYS:
            assert f'"{key}"' not in dumped, (name, key)
    await jobs.join_all()  # start_job 起的后台任务跑完再清库


async def test_failed_rule_turn_is_not_replayed_as_answer(st: Setup):
    """规则问答报错（这里是次数上限）：错误原样返回；同一个幂等键重发不会拿到空回答。"""
    await configure(per_user_10min=1)
    rules_llm.replies = [STORM]
    await ask(st, "风暴会怎样")
    first = await error(turn("风暴后退几格", st.alice, key="r1", edition_id=st.edition.id))
    assert first.code == "RUL_TOO_MANY"
    again = await error(turn("风暴后退几格", st.alice, key="r1", edition_id=st.edition.id))
    assert again.code == "AGT_FAILED"
    async with UnitOfWork() as s:
        t = (await s.scalars(select(AgtTurn))).one()
    assert t.status == "FAILED" and t.stop_reason == "RUL_TOO_MANY" and t.result is None


async def test_tool_facts_for_model(st: Setup):
    """真实模型测试发现：店员桌况的空桌数；时间按门店当地时间给模型（UTC 会被当成当地时间）。"""
    async with UnitOfWork() as s:
        staff = await subject_of(s, MANAGER)
        visitor = await subject_of(s, None, network=NET, visitor="v1")
    board = await tools.call(tools.Ctx(staff, NET, "", new_id()), "table_board", {}, [])
    assert board.result is not None
    data = board.result.for_model
    assert data["free"] == data["total"] - len(data["busy"]) > 0
    hours = await tools.call(tools.Ctx(visitor, NET, "v1", new_id()), "opening_hours", {}, [])
    assert hours.result is not None
    shown = json.dumps(hours.result.for_model, ensure_ascii=False)
    assert "Z" not in shown and "+00:00" not in shown
    when = clock.now()
    assert tools.scrub({"at": when}) == {
        "at": when.astimezone(clock.DISPLAY_TZ).strftime("%Y-%m-%d %H:%M")
    }


async def test_rules_question_without_game_goes_to_agent_for_staff(st: Setup):
    """店员没选桌游就问规则：交给助手（按桌游名查）；访客仍提示入桌后才能问。"""
    agent.script = ["请告诉我是哪款桌游"]
    out = await turn("星港商人的风暴怎么算", CLERK)
    assert out.route == "AGENT"
    out = await turn("星港商人的风暴怎么算", None, visitor="v-rules")
    assert out.route == "BASIC" and out.basic is not None
    assert out.basic.kind == "RULES_LOCKED"
