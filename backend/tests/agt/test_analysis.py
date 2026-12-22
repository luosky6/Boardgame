"""S27c 经营分析（验收用例 S27c-AC-01~08）。只用模拟模型，不联网。"""

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.agt.adapters.llm import ToolCall, ToolResult
from app.agt.adapters.llm import mock as agent
from app.agt.schemas import TurnIn, TurnOut
from app.agt.service import loop, tools
from app.agt.service.subject import subject_of
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.str import service as str_service
from tests.gam.helpers import CLERK, MANAGER
from tests.rul.helpers import Setup, setup

NET = "10.0.0.1"
ANALYZE = {n for n in tools.TOOLS if n.startswith("analyze_")}
ANALYST = Principal(
    actor_type=CLERK.actor_type,
    actor_id=CLERK.actor_id,
    staff_id=CLERK.staff_id,
    role_code=CLERK.role_code,
    permissions=CLERK.permissions | {"dat.report.view"},
)


@pytest.fixture
async def st() -> Setup:
    agent.reset()
    out = await setup()
    yield out
    agent.reset()


async def turn(text_: str, by: Principal | None) -> TurnOut:
    return await loop.turn(TurnIn(text=text_), by, network=NET, key=str(new_id()))


def offered() -> set[str]:
    return {t.name for t in agent.calls[-1][2]}


def model_saw() -> dict[str, Any]:
    """最后一次交给模型的工具结果。"""
    blocks = agent.calls[-1][1][-1].blocks
    res = [b for b in blocks if isinstance(b, ToolResult)][-1]
    return json.loads(res.content)


async def run(by: Principal, name: str, args: dict[str, Any]) -> tools.Outcome:
    async with UnitOfWork() as s:
        who = await subject_of(s, by)
    ctx = tools.Ctx(who=who, network=NET, visitor="", turn_id=new_id())
    return await tools.call(ctx, name, args, [])


async def test_manager_asks_business_overview(st: Setup):
    """AC-01、AC-07：店长问生意；默认最近 7 个营业日；回答带数据来源卡片。"""
    assert len(ANALYZE) == 6
    agent.script = [ToolCall("c1", "analyze_overview", {}), "这周经营收入……（来源：店铺状况）"]
    out = await turn("这周生意怎么样", MANAGER)
    assert out.route == "AGENT" and out.agent is not None
    assert ANALYZE <= offered()
    async with UnitOfWork() as s:
        today = await str_service.business_day(s)
    card = next(c for c in out.agent.cards if c.kind == "ANALYSIS")
    assert card.data == {
        "report": "OVERVIEW",
        "start": str(today - timedelta(days=7)),
        "end": str(today - timedelta(days=1)),
    }
    seen = model_saw()
    assert seen["source"] == "后台·店铺状况"
    assert seen["range"] == f"{today - timedelta(days=7)} ~ {today - timedelta(days=1)}"
    assert len(seen["current"]["daily_visits"]) == 7
    assert "仅供参考" in agent.calls[-1][0]  # 提示词第 6 条


async def test_staff_without_permission_gets_no_analysis(st: Setup):
    """AC-02：店员默认没有 dat.report.view：不交给模型，模型硬要调用也不执行。"""
    assert not CLERK.has("dat.report.view")
    agent.script = [ToolCall("c1", "analyze_overview", {}), "好的"]
    await turn("这周生意怎么样", CLERK)
    assert not ANALYZE & offered()
    assert model_saw()["error"] == "NO_SUCH_TOOL"
    got = await run(CLERK, "analyze_payback", {})
    assert got.outcome == "DENIED"


async def test_staff_with_permission_can_analyze(st: Setup):
    """AC-03：店长给店员分配了 dat.report.view 就能用。"""
    agent.script = [ToolCall("c1", "analyze_purchase", {}), "好的"]
    out = await turn("哪些桌游该补货", ANALYST)
    assert ANALYZE <= offered()
    assert out.agent is not None
    assert [c.data for c in out.agent.cards if c.kind == "ANALYSIS"][0]["report"] == "PURCHASE"


async def test_customer_has_no_analysis(st: Setup):
    """AC-08：顾客没有分析工具。"""
    agent.script = ["好的"]
    await turn("你们店这周生意怎么样", st.alice)
    assert not ANALYZE & offered()


async def test_range_over_limit_is_refused(st: Setup):
    """AC-05：超过报表的日期上限，返回报表原来的错误码。"""
    got = await run(MANAGER, "analyze_overview", {"start": "2020-01-01", "end": "2026-12-01"})
    assert got.outcome == "ERROR" and got.reason == "DAT_RANGE"
    assert got.result is not None and got.result.card is None
    assert "limit" in got.result.for_model
    got = await run(MANAGER, "analyze_ops", {"start": "2026-12-10", "end": "2026-12-01"})
    assert got.reason == "DAT_RANGE"


async def test_empty_data_stays_empty(st: Setup):
    """AC-06：没有数据的比率为空，不是 0；只给一个日期就是那一天。"""
    day = date(2026, 12, 1)
    got = await run(MANAGER, "analyze_overview", {"start": str(day)})
    assert got.outcome == "OK" and got.result is not None
    data = got.result.for_model
    assert data["range"] == f"{day} ~ {day}"
    cur = data["current"]
    assert cur["visits"] == 0
    assert cur["member_share"] is None and cur["stay_avg_minutes"] is None
    assert data["vs_previous"]["visits"] is None
    got = await run(MANAGER, "analyze_ops", {"start": str(day), "end": str(day)})
    assert got.result is not None
    assert got.result.for_model["reservations"]["arrival_rate"] is None


async def test_every_analysis_tool_runs(st: Setup):
    """六个工具在空库上都能执行，结果都带来源（AC-04 的个人字段检查在 test_turns）。"""
    for name in sorted(ANALYZE):
        got = await run(MANAGER, name, {})
        assert got.outcome == "OK", (name, got.reason)
        assert got.result is not None and got.result.card is not None
        assert got.result.card.kind == "ANALYSIS"
        assert got.result.for_model["source"].startswith("后台·")
