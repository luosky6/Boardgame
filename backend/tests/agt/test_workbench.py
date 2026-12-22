"""S27d 店长工作台（验收用例 S27d-AC-01~12）。只用模拟模型，不联网。"""

import asyncio
import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.agt.models import AgtJob, AgtTurn
from app.agt.schemas import TurnIn
from app.agt.service import hub, jobs, loop, verify, workbench
from app.agt.service import settings as agt_settings
from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings as get_app_settings
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.plt.models import AuditLog
from app.plt.service import audit
from app.rul import service as rul
from app.str import service as str_service
from app.txn import service as txn
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import Setup, setup
from tests.txn import helpers as txn_helpers

WB = "/api/v1/agt/wb"
WIN = "win-aaaaaaaa"
OTHER = MANAGER.__class__(
    actor_type="USER",
    actor_id="manager2",
    staff_id=uuid.uuid4(),
    role_code="manager",
    permissions=MANAGER.permissions,
)


@pytest.fixture
async def st() -> Setup:
    agent.reset()
    out = await setup()
    yield out
    await jobs.join_all()
    agent.reset()


async def call(by: Principal, method: str, path: str, body: Any = None, **h: str) -> Any:
    async with client(by) as c:
        return await c.request(method, WB + path, json=body, headers=h)


async def new_session(by: Principal = MANAGER) -> str:
    r = await call(by, "POST", "/sessions", {})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = await call(by, "POST", f"/sessions/{sid}/hold", {"window": WIN})
    assert r.json() == {"mine": True}
    return sid


async def ask(sid: str, text: str, by: Principal = MANAGER, key: str | None = None) -> str:
    r = await call(
        by,
        "POST",
        f"/sessions/{sid}/turns",
        {"text": text, "window": WIN},
        **{"Idempotency-Key": key or str(new_id())},
    )
    assert r.status_code == 202, r.text
    turn_id = r.json()["turn_id"]
    await hub.join(uuid.UUID(turn_id))
    return turn_id


async def entries(sid: str, by: Principal = MANAGER) -> list[dict[str, Any]]:
    r = await call(by, "GET", f"/sessions/{sid}/entries")
    assert r.status_code == 200, r.text
    return r.json()


def kinds(es: list[dict[str, Any]]) -> list[str]:
    return [e["kind"] for e in es]


async def test_permission_required(st: Setup):
    """AC-02：没有 agt.workbench 的店员被拒绝。"""
    r = await call(CLERK, "GET", "/sessions")
    assert r.status_code == 403
    r = await call(CLERK, "POST", "/sessions", {})
    assert r.status_code == 403


async def test_sessions_are_private(st: Setup):
    """会话只有创建者本人能看，别的店长也看不到。"""
    sid = await new_session()
    r = await call(OTHER, "GET", f"/sessions/{sid}/entries")
    assert r.status_code == 404
    assert (await call(OTHER, "GET", "/sessions")).json() == []
    mine = (await call(MANAGER, "GET", "/sessions")).json()
    assert [s["id"] for s in mine] == [sid]


async def test_turn_with_two_tools_streams_and_records(st: Setup):
    """AC-03：调用两个分析工具后作答；条目里有两行步骤、来源卡片和回答；标题取第一句。"""
    sid = await new_session()
    agent.script = [
        [ToolCall("c1", "analyze_overview", {}), ToolCall("c2", "analyze_channels", {})],
        "这周经营情况如下（来源：店铺状况、获客渠道）。",
    ]
    await ask(sid, "这周生意怎么样，客人从哪来")
    es = await entries(sid)
    assert kinds(es) == ["ASK", "STEP", "RESULT", "STEP", "RESULT", "ANSWER"]
    assert [e["data"]["tool"] for e in es if e["kind"] == "STEP"] == [
        "analyze_overview",
        "analyze_channels",
    ]
    assert es[-1]["data"]["text"].startswith("这周经营情况")
    assert es[-1]["data"]["unverified"] == []
    title = (await call(MANAGER, "GET", "/sessions")).json()[0]["title"]
    assert title == "这周生意怎么样，客人从哪来"
    # 工作台的系统提示和更长的回答
    system, _, offered = agent.calls[0]
    assert "工作台" in system
    assert {"analyze_overview", "analyze_channels"} <= {t.name for t in offered}


async def test_sse_replays_entries_then_done(st: Setup):
    """页面晚到或重连：先补库里的条目，再收到 done。"""
    sid = await new_session()
    agent.script = ["好的"]
    turn_id = await ask(sid, "你好")
    async with client(MANAGER) as c:
        r = await c.get(f"{WB}/turns/{turn_id}/events", params={"after": 1})
    assert r.status_code == 200
    events = [json.loads(x[5:]) for x in r.text.split("\n\n") if x.startswith("data:")]
    assert [e["type"] for e in events] == ["entry", "done"]
    assert events[0]["entry"]["kind"] == "ANSWER"


async def test_live_events_delta_step_entry(st: Setup):
    """实时事件：工具开始（step）、回答片段（delta）、新条目（entry）、done。"""
    sid = await new_session()
    gate = asyncio.Event()

    async def wait() -> None:
        await gate.wait()

    agent.on_call = wait
    agent.script = [ToolCall("c1", "analyze_overview", {}), "回答在这里"]
    async with client(MANAGER) as c:
        r = await c.post(
            f"{WB}/sessions/{sid}/turns",
            json={"text": "生意", "window": WIN},
            headers={"Idempotency-Key": "k1"},
        )
    turn_id = uuid.UUID(r.json()["turn_id"])
    async with UnitOfWork() as s:
        gen = await workbench.events(s, turn_id, MANAGER, after=0)
    got: list[dict[str, Any]] = []

    async def read() -> None:
        async for chunk in gen:
            if chunk.startswith("data:"):
                got.append(json.loads(chunk[5:]))

    reader = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    gate.set()
    await asyncio.wait_for(reader, 10)
    types = [e["type"] for e in got]
    assert "step" in types and "delta" in types and types[-1] == "done"
    assert "".join(e["text"] for e in got if e["type"] == "delta") == "回答在这里"
    assert [e["entry"]["kind"] for e in got if e["type"] == "entry"] == [
        "ASK",
        "STEP",
        "RESULT",
        "ANSWER",
    ]


async def test_stop_keeps_steps(st: Setup):
    """AC-07：点停止后不再调用模型；已有步骤保留，追加"已停止"。"""
    sid = await new_session()
    n = 0
    holder: dict[str, uuid.UUID] = {}

    async def second_call_hangs() -> None:
        nonlocal n
        n += 1
        if n == 2:
            async with UnitOfWork() as s:
                await workbench.stop_turn(s, holder["id"], MANAGER)
            await asyncio.sleep(30)  # 模型正在输出：停止会直接取消

    agent.on_call = second_call_hangs
    agent.script = [ToolCall("c1", "analyze_overview", {}), "不会出现", "也不会"]
    async with client(MANAGER) as c:
        r = await c.post(
            f"{WB}/sessions/{sid}/turns",
            json={"text": "生意", "window": WIN},
            headers={"Idempotency-Key": "k-stop"},
        )
    holder["id"] = uuid.UUID(r.json()["turn_id"])
    await asyncio.wait_for(hub.join(holder["id"]), 10)
    assert len(agent.calls) == 2
    es = await entries(sid)
    assert kinds(es) == ["ASK", "STEP", "RESULT", "NOTE"]
    assert es[-1]["data"]["stop"] == "USER"
    async with UnitOfWork() as s:
        t = await s.get(AgtTurn, holder["id"])
        assert t is not None and t.status == "STOPPED" and t.stop_reason == "USER"


async def test_other_window_read_only_and_idempotent(st: Setup):
    """别的窗口 45 秒内只读；force 抢过来。同一幂等键再提交返回原来那一轮。"""
    sid = await new_session()
    r = await call(MANAGER, "POST", f"/sessions/{sid}/hold", {"window": "win-bbbbbbbb"})
    assert r.json() == {"mine": False}
    r = await call(
        MANAGER,
        "POST",
        f"/sessions/{sid}/turns",
        {"text": "你好", "window": "win-bbbbbbbb"},
        **{"Idempotency-Key": "k2"},
    )
    assert r.status_code == 409 and r.json()["code"] == "AGT_SESSION_HELD"
    agent.script = ["好的"]
    first = await ask(sid, "你好", key="k3")
    again = await ask(sid, "你好", key="k3")
    assert first == again
    assert len(agent.calls) == 1
    r = await call(
        MANAGER, "POST", f"/sessions/{sid}/hold", {"window": "win-bbbbbbbb", "force": True}
    )
    assert r.json() == {"mine": True}


async def test_history_and_no_turn_cap_for_manager(st: Setup):
    """AC-11：店长不设每轮费用上限（只受步数限制）；上一轮的问答带进下一轮。"""
    sid = await new_session()
    agent.script = ["第一轮回答"]
    await ask(sid, "第一问")
    # 很多步的工具调用：S27a 店长每轮有费用上限，工作台没有，只到 wb_steps 停
    agent.script = [ToolCall(f"c{i}", "analyze_overview", {}) for i in range(25)]
    await ask(sid, "第二问")
    msgs = agent.calls[1][1]
    assert msgs[0].role == "user" and "第一问" in msgs[0].blocks[0].text
    assert msgs[1].role == "assistant" and msgs[1].blocks[0].text == "第一轮回答"
    assert len(agent.calls) == 1 + 20
    es = await entries(sid)
    assert es[-1]["kind"] == "NOTE" and es[-1]["data"]["stop"] == "STEPS"
    r = await call(MANAGER, "GET", "/usage")
    assert r.json()["today_micro"] > 0 and r.json()["last_turn_micro"] > 0


async def test_one_running_turn_per_person(st: Setup):
    sid = await new_session()
    gate = asyncio.Event()

    async def wait() -> None:
        await gate.wait()

    agent.on_call = wait
    agent.script = ["一", "二"]
    async with client(MANAGER) as c:
        r = await c.post(
            f"{WB}/sessions/{sid}/turns",
            json={"text": "一", "window": WIN},
            headers={"Idempotency-Key": "a"},
        )
        r2 = await c.post(
            f"{WB}/sessions/{sid}/turns",
            json={"text": "二", "window": WIN},
            headers={"Idempotency-Key": "b"},
        )
        listed = (await c.get(f"{WB}/sessions")).json()
        busy_delete = await c.delete(f"{WB}/sessions/{sid}")
    assert r2.status_code == 409 and r2.json()["code"] == "AGT_BUSY"
    assert listed[0]["running_turn_id"] == r.json()["turn_id"]
    assert busy_delete.status_code == 409
    gate.set()
    await hub.join(uuid.UUID(r.json()["turn_id"]))
    r = await call(MANAGER, "DELETE", f"/sessions/{sid}")
    assert r.status_code == 204
    async with UnitOfWork() as s:
        left = await s.scalar(select(AgtTurn.id).where(AgtTurn.session_id == uuid.UUID(sid)))
    assert left is not None  # 运行记录保留
    async with UnitOfWork() as s:
        logged = await s.scalar(select(AuditLog.target_id).where(AuditLog.action == "agt.session"))
    assert logged == sid  # 删除写审计（不含标题）


def test_number_check():
    """spec §7：回答里的数字在工具结果里找不到就标出来；分转元、日期时间不查。"""
    res = ['{"current":{"revenue_fen":1234560,"visits":186,"rate":"41.2%"}}']
    assert verify.unverified("收入 ¥12,345.60，186 人次，利用率 41.2%，12-15 14:30", res) == []
    assert verify.unverified("收入 12345.6 元，人次 190，占比 83.0%", res) == ["190", "83.0"]
    assert verify.unverified("随便说 3 个", res) == []
    assert verify.unverified("已开始生成 2026-11 的月度小结", res) == []  # 年月不算数字


# ---------- T04 工作台工具和卡片 ----------


async def card_entries(sid: str, kind: str = "CARD") -> list[dict[str, Any]]:
    return [e["data"]["card"]["data"] for e in await entries(sid) if e["kind"] == kind]


async def confirm(card_id: str) -> Any:
    async with client(MANAGER) as c:
        return await c.post(f"/api/v1/agt/cards/{card_id}/confirm")


async def put_settings(by: Principal, path: str, body: Any, key: str) -> Any:
    async with client(by) as c:
        return await c.put(
            "/api/v1" + path,
            json=body,
            headers={"Idempotency-Key": key, "X-Request-ID": f"agtcard-{key}"},
        )


async def test_config_card_then_confirm(st: Setup):
    """AC-04：改基础查询推荐数 3 → 5 出卡片；确认前不变；确认后由原接口保存并写审计。"""
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "read_config", {"target": "rul.basic"}),
        ToolCall("c2", "propose_config", {"target": "rul.basic", "changes": {"pick_count": 5}}),
        "已出卡片，请确认。",
    ]
    await ask(sid, "把基础查询的推荐数改成 5")
    [card] = await card_entries(sid)
    assert card["action"] == "CONFIG"
    assert card["display"]["changes"] == [{"field": "pick_count", "before": 3, "after": 5}]
    async with UnitOfWork() as s:
        assert (await rul.get_basic_settings(s)).pick_count == 3
    r = await confirm(card["card_id"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["action"] == "CONFIG" and d["params"]["path"] == "/rul/basic/settings"
    res = await put_settings(MANAGER, d["params"]["path"], d["params"]["after"], card["card_id"])
    assert res.status_code == 200, res.text
    async with UnitOfWork() as s:
        assert (await rul.get_basic_settings(s)).pick_count == 5
        logs = await audit.query(s, action_prefix="rul.", limit=5)
    assert any(x.request_id == f"agtcard-{card['card_id']}" for x in logs)


async def test_config_card_stale(st: Setup):
    """AC-05：卡片生成后设置被后台页面改过，确认时报冲突，不覆盖。"""
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "propose_config", {"target": "rul.basic", "changes": {"pick_count": 5}}),
        "好",
    ]
    await ask(sid, "推荐数改成 5")
    [card] = await card_entries(sid)
    async with UnitOfWork() as s:
        now = await rul.get_basic_settings(s)
    res = await put_settings(
        MANAGER, "/rul/basic/settings", now.model_copy(update={"pick_count": 4}).model_dump(), "x"
    )
    assert res.status_code == 200, res.text
    r = await confirm(card["card_id"])
    assert r.status_code == 409 and r.json()["code"] == "AGT_CARD_STALE"
    async with UnitOfWork() as s:
        assert (await rul.get_basic_settings(s)).pick_count == 4


async def test_config_invalid_value_rejected(st: Setup):
    """超出范围、未知字段：不出卡片，原因交给模型。"""
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "propose_config", {"target": "rul.basic", "changes": {"pick_count": 9}}),
        ToolCall("c2", "propose_config", {"target": "rul.basic", "changes": {"nope": 1}}),
        "改不了",
    ]
    await ask(sid, "推荐数改成 9")
    es = await entries(sid)
    steps = [e["data"] for e in es if e["kind"] == "STEP"]
    assert [x["error"] for x in steps] == ["INVALID", "INVALID"]
    assert "CARD" not in kinds(es)


async def test_refund_gives_page_link(st: Setup):
    """AC-06：退款不出卡片，给出财务页面入口；退款类工具根本不提供。"""
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "open_page", {"page": "FINANCE", "why": "给订单退款"}),
        "请到财务页",
    ]
    await ask(sid, "给刚才那桌退款 20 元")
    es = await entries(sid)
    assert "CARD" not in kinds(es)
    [link] = await card_entries(sid, "LINK")
    assert link["path"] == "/admin/finance"
    offered = {t.name for t in agent.calls[0][2]}
    assert not any("refund" in n for n in offered)
    assert {"open_page", "propose_config", "propose_pricing_draft"} <= offered


async def test_pricing_draft_only(st: Setup):
    """AC-12：价格卡片确认后只新建草稿版本。"""
    async with UnitOfWork() as s:
        types = await str_service.list_table_types(s)
    conf = txn_helpers.config(str(types[0].id)).model_dump(mode="json")
    conf["rates"]["WORKDAY"][str(types[0].id)]["hourly_fen"] = 1500
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "propose_pricing_draft", {"name": "工作日涨价", "config": conf}),
        "已出卡片",
    ]
    await ask(sid, "工作日每小时改成 15 元")
    [card] = await card_entries(sid)
    assert card["action"] == "PRICING_DRAFT"
    r = await confirm(card["card_id"])
    d = r.json()
    async with client(MANAGER) as c:
        res = await c.post(
            "/api/v1/txn/pricing-versions",
            json=d["params"],
            headers={"Idempotency-Key": card["card_id"]},
        )
    assert res.status_code == 201, res.text
    async with UnitOfWork() as s:
        rows = await txn.list_versions(s)
    assert [r.status for r in rows] == ["DRAFT"]


async def test_workbench_tools_not_in_mobile(st: Setup):
    """工作台工具只在工作台提供，手机端的助手看不到也调不了。"""
    agent.script = ["好"]
    await loop.turn(TurnIn(text="这周生意怎么样"), MANAGER, network="1.1.1.1", key="m1")
    offered = {t.name for t in agent.calls[-1][2]}
    assert "propose_config" not in offered and "open_page" not in offered


async def test_personal_info_not_saved(st: Setup):
    """AC-10：交给模型的结果和保存的会话不含顾客昵称、会员编号。"""
    sid = await new_session()
    agent.script = [ToolCall("c1", "free_tables", {}), ToolCall("c2", "open_tickets", {}), "好"]
    await ask(sid, "现在桌况和工单")
    raw = json.dumps(await entries(sid), ensure_ascii=False)
    for key in ("nickname", "user_code", "phone", "alice"):
        assert key not in raw


# ---------- T05 文件 ----------


@pytest.fixture
def file_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_app_settings(), "agt_file_dir", str(tmp_path))
    return tmp_path


async def upload(sid: str, name: str, data: bytes, by: Principal = MANAGER) -> Any:
    async with client(by) as c:
        return await c.post(f"{WB}/sessions/{sid}/files", params={"name": name}, content=data)


async def test_files_upload_list_download_delete(st: Setup, file_dir):
    sid = await new_session()
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = await upload(sid, "../../收据.png", png)
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["name"] == "收据.png" and f["mime"] == "image/png" and f["size"] == len(png)
    r = await upload(sid, "账.csv", "日期,金额\n12-15,100\n".encode())
    assert r.status_code == 201, r.text
    # 类型不对、内容和扩展名对不上、别人的会话
    assert (await upload(sid, "a.exe", b"MZ")).json()["code"] == "AGT_FILE_TYPE"
    assert (await upload(sid, "fake.pdf", b"hello")).json()["code"] == "AGT_FILE_TYPE"
    assert (await upload(sid, "x.png", png, by=OTHER)).status_code == 404
    listed = (await call(MANAGER, "GET", f"/sessions/{sid}/files")).json()
    assert [x["name"] for x in listed] == ["收据.png", "账.csv"]
    async with client(MANAGER) as c:
        got = await c.get(f"{WB}/files/{f['id']}")
    assert got.status_code == 200 and got.content == png
    assert (await call(OTHER, "GET", f"/files/{f['id']}")).status_code == 404
    # 模型只看到名字和大小
    agent.script = [ToolCall("c1", "list_files", {}), "有两个文件"]
    await ask(sid, "我传了哪些文件")
    step = next(e for e in await entries(sid) if e["kind"] == "STEP")
    assert "收据.png" in step["data"]["shown"]
    assert (await call(MANAGER, "DELETE", f"/files/{f['id']}")).status_code == 204
    assert len(list(file_dir.rglob("*"))) == 2  # 门店目录 + 剩下的 csv
    assert (await call(MANAGER, "DELETE", f"/sessions/{sid}")).status_code == 204
    assert [p for p in file_dir.rglob("*") if p.is_file()] == []


async def test_file_too_big(st: Setup, file_dir):
    sid = await new_session()
    async with UnitOfWork() as s:
        conf = await agt_settings.get_settings(s)
        await agt_settings.put_settings(s, conf.model_copy(update={"wb_file_mb": 1}), actor=MANAGER)
    r = await upload(sid, "big.csv", b"a," * (600 * 1024))
    assert r.status_code == 422 and r.json()["code"] == "AGT_FILE_TOO_BIG"
    assert [p for p in file_dir.rglob("*") if p.is_file()] == []


# ---------- T06 后台任务 ----------


async def test_job_runs_in_background(st: Setup):
    """AC-08：模型开始月度小结；页面关掉不影响，任务列表能看到进度和结果，完成后提醒（未看）。"""
    sid = await new_session()
    month = "2026-11"
    agent.script = [
        ToolCall("c1", "start_job", {"kind": "MONTH_SUMMARY", "month": month}),
        "已开始，完成后会提醒",
    ]
    await ask(sid, "帮我做一份 11 月的经营小结")
    assert "JOB" in kinds(await entries(sid))
    await jobs.join_all()
    [j] = (await call(MANAGER, "GET", "/jobs")).json()
    assert j["status"] == "DONE" and j["progress"] == 100 and not j["seen"]
    assert j["result"]["range"] == "2026-11-01 ~ 2026-11-30"
    assert set(j["result"]) >= {"overview", "ops", "channels", "purchase"}
    assert (await call(MANAGER, "POST", f"/jobs/{j['id']}/seen")).json()["seen"]
    assert (await call(OTHER, "GET", "/jobs")).json() == []


async def test_job_fail_then_retry(st: Setup, monkeypatch):
    """AC-09：中途失败显示原因；重试后完成，结果只写一次。"""
    calls = {"n": 0}
    real = jobs.HANDLERS["MONTH_SUMMARY"]

    async def flaky(params, progress):
        calls["n"] += 1
        if calls["n"] == 1:
            await progress(50, "取运营情况")
            raise jobs.JobFailed("REPORT_ERROR")
        return await real(params, progress)

    monkeypatch.setitem(jobs.HANDLERS, "MONTH_SUMMARY", flaky)
    async with UnitOfWork() as s:
        await jobs.create(
            s,
            owner=MANAGER.staff_id,
            kind="MONTH_SUMMARY",
            params={"month": "2026-11"},
            session_id=None,
        )
    await jobs.kick()
    await jobs.join_all()
    [j] = (await call(MANAGER, "GET", "/jobs")).json()
    assert j["status"] == "FAILED" and j["error"] == "REPORT_ERROR" and j["result"] is None
    r = await call(MANAGER, "POST", f"/jobs/{j['id']}/retry")
    assert r.status_code == 200, r.text
    await jobs.join_all()
    [j] = (await call(MANAGER, "GET", "/jobs")).json()
    assert j["status"] == "DONE" and j["result"]["month"] == "2026-11" and j["attempts"] == 1


async def test_job_restart_requeues(st: Setup):
    """进程重启：心跳停了的运行中任务重新排队；满 3 次标失败。并发上限 2。"""
    async with UnitOfWork() as s:
        ids = [
            (
                await jobs.create(
                    s,
                    owner=MANAGER.staff_id,
                    kind="MONTH_SUMMARY",
                    params={"month": "2026-11"},
                    session_id=None,
                )
            ).id
            for _ in range(2)
        ]
        old = clock.now() - timedelta(minutes=5)
        for i, jid in enumerate(ids):
            job = await s.get(AgtJob, jid)
            job.status, job.started_at, job.heartbeat_at = "RUNNING", old, old
            job.attempts = 1 if i == 0 else 3
    async with UnitOfWork() as s:
        assert await jobs.sweep(s) == 2
    async with UnitOfWork() as s:
        a, b = (await s.get(AgtJob, ids[0])), (await s.get(AgtJob, ids[1]))
        assert a.status == "QUEUED" and b.status == "FAILED" and b.error == "RESTARTED"
    await jobs.kick()
    await jobs.join_all()
    async with UnitOfWork() as s:
        assert (await s.get(AgtJob, ids[0])).status == "DONE"


async def test_job_cancel(st: Setup):
    gate = asyncio.Event()

    async def slow(params, progress):
        await progress(10, "等待")
        await gate.wait()
        return {}

    jobs.HANDLERS["SLOW"] = slow
    try:
        async with UnitOfWork() as s:
            job = await jobs.create(
                s, owner=MANAGER.staff_id, kind="SLOW", params={}, session_id=None
            )
        await jobs.kick()
        await asyncio.sleep(0.05)
        r = await call(MANAGER, "POST", f"/jobs/{job.id}/cancel")
        assert r.json()["status"] == "CANCELLED"
        await jobs.join_all()
        async with UnitOfWork() as s:
            assert (await s.get(AgtJob, job.id)).status == "CANCELLED"
    finally:
        jobs.HANDLERS.pop("SLOW")


async def test_card_entry_shows_status(st: Setup):
    """重开页面：卡片条目带当前状态。"""
    sid = await new_session()
    agent.script = [
        ToolCall("c1", "propose_config", {"target": "rul.basic", "changes": {"pick_count": 5}}),
        "好",
    ]
    await ask(sid, "推荐数改成 5")
    [card] = [e for e in await entries(sid) if e["kind"] == "CARD"]
    assert card["data"]["status"] == "PROPOSED"
    async with client(MANAGER) as c:
        await c.post(f"/api/v1/agt/cards/{card['data']['card']['data']['card_id']}/cancel")
    [card] = [e for e in await entries(sid) if e["kind"] == "CARD"]
    assert card["data"]["status"] == "CANCELLED"
