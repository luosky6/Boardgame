"""S24b 完整教学：取讲稿、起草、确认、依据变动。只用自编规则和模拟模型。"""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.agt.models import AgtCostLedger, AgtJob
from app.agt.service import jobs
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError, Forbidden
from app.plt.models import AuditLog
from app.rul.adapters import mock_build
from app.rul.adapters.llm import mock
from app.rul.models import RuleKb, RuleLessonStep
from app.rul.service import build, compose, drafting, lesson
from app.rul.service import kb as kbs
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import Setup, ask, configure, setup
from tests.rul.test_library import call, review_all, tested
from tests.ses.helpers import customer

# 故意不按顺序：显示时按种类排
STEPS: list[dict[str, Any]] = [
    {"kind": "PITFALL", "title": "停靠费", "text": "停靠费是 3 枚金币。", "refs": ["P01"]},
    {"kind": "GOAL", "title": "目标", "text": "先集齐 5 座灯塔。", "refs": ["S01"]},
    {"kind": "TURN", "title": "装货", "text": "每回合最多装 3 箱。", "refs": ["S02", "S01"]},
    {"kind": "SETUP", "title": "准备", "text": "把船放好。", "refs": ["S02"]},
    {"kind": "END", "title": "结束", "text": "弃到 6 张，补满市场。", "refs": ["S07"]},
]


@pytest.fixture
async def st() -> Setup:
    out = await setup()
    yield out
    await jobs.join_all()
    mock.reset()


async def add(kb_id: Any, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    for x in steps or STEPS:
        r = await call("POST", f"/kbs/{kb_id}/lesson", x)
        assert r.status_code == 200, r.text
    return r.json()


async def read(st: Setup, step: int = 1, *, by: Any = None, rev: str | None = None) -> Any:
    q = f"?step={step}" + (f"&rev={rev}" if rev else "")
    return await call("GET", f"/lessons/{st.edition.id}{q}", by=by or st.alice)


async def games(who: Principal) -> Any:
    async with UnitOfWork() as s:
        return (await kbs.list_games(s, who)).games[0]


async def cost_rows() -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(AgtCostLedger)) or 0


async def test_read_in_fixed_order(st: Setup):
    """AC-01、03：按固定顺序一次一段，带页码；不调用模型、没有费用。"""
    assert not (await games(st.alice)).has_lesson
    out = await add(st.kb.id)
    assert out["lesson_ready"] and out["lesson_missing"] == []
    assert (await games(st.alice)).has_lesson
    msg = await ask(st, "教我们玩吧")
    assert (msg.result, msg.suggest_ticket) == ("TEACH", "TEACH")

    first = (await read(st)).json()
    assert (first["step"], first["total"], first["restarted"]) == (1, 5, False)
    got = [(await read(st, i, rev=first["rev"])).json() for i in range(1, 6)]
    assert [x["kind"] for x in got] == ["GOAL", "SETUP", "TURN", "END", "PITFALL"]
    assert got[2]["cites"] == ["规则书第 2 页", "规则书第 1 页"]
    assert got[4]["cites"] == ["官方勘误第 1 页"]
    assert (await read(st, 6)).status_code == 404
    assert (await read(st, 2, by=CLERK)).status_code == 200
    assert mock.calls == [] and await cost_rows() == 0


async def test_not_offered_until_complete(st: Setup):
    """AC-02：没有讲稿、缺必需的种类、有一段没确认，都不提供。"""
    assert (await read(st)).json()["code"] == "RUL_NO_LESSON"
    out = await add(st.kb.id, STEPS[:-1])
    assert out["lesson_missing"] == ["END"] and not out["lesson_ready"]
    assert (await read(st)).status_code == 404
    out = await add(st.kb.id, STEPS[-1:])
    assert (await read(st)).status_code == 200
    async with UnitOfWork() as s:
        (await s.get(RuleLessonStep, uuid.UUID(out["lesson"][0]["id"]))).confirmed_at = None
    assert (await read(st)).status_code == 404
    assert not (await games(st.alice)).has_lesson


async def test_available_after_limits(st: Setup):
    """AC-05：本桌次数用完后，普通问题不能问，"教我们玩"和讲稿仍可用。"""
    await add(st.kb.id)
    await configure(per_table_day=1)
    await ask(st, "教我们玩")
    with pytest.raises(AppError) as e:
        await ask(st, "风暴后退几格")
    assert e.value.code == "RUL_TABLE_LIMIT"
    assert (await ask(st, "完整教一遍")).result == "TEACH"
    assert (await read(st, 2)).status_code == 200


async def test_only_seated_or_staff(st: Setup):
    """AC-06：没入桌、离桌后、功能关闭都不能取。"""
    await add(st.kb.id)
    outside = await customer("bob")
    r = await read(st, by=outside)
    assert (r.status_code, r.json()["code"]) == (403, "RUL_NOT_SEATED")
    await configure(enabled=False)
    with pytest.raises(Forbidden):
        async with UnitOfWork() as s:
            await lesson.read(s, st.edition.id, 1, None, principal=st.alice)


async def test_changed_lesson_restarts(st: Setup):
    """AC-07：讲稿改过，从第 1 段重新开始并说明。"""
    out = await add(st.kb.id)
    rev = (await read(st)).json()["rev"]
    x = out["lesson"][2]
    body = {k: x[k] for k in ("kind", "title", "refs")} | {"text": "每回合最多装 3 箱货物。"}
    assert (await call("PUT", f"/kbs/{st.kb.id}/lesson/{x['id']}", body)).status_code == 200
    got = (await read(st, 4, rev=rev)).json()
    assert (got["step"], got["restarted"]) == (1, True) and got["rev"] != rev


async def test_draft_for_published_kb(st: Setup):
    """AC-09：给线上版起草，全部待确认；确认完即可用，测试结果不作废；审计没有原文。"""
    async with client(MANAGER) as c:
        r = await c.post(
            "/api/v1/agt/wb/rule-lessons",
            json={"kb_id": str(st.kb.id)},
            headers={"Idempotency-Key": "k"},
        )
    assert r.status_code == 200, r.text
    await jobs.join_all()
    async with UnitOfWork() as s:
        job = await s.get(AgtJob, uuid.UUID(r.json()["id"]))
        assert (job.status, job.error) == ("DONE", None)
        assert job.result["lesson"] == 6 and job.result["cost_micro"] > 0
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()
    assert len(out["lesson"]) == 6 and not any(x["confirmed"] for x in out["lesson"])
    assert (await read(st)).status_code == 404
    for x in out["lesson"]:
        body = {k: x[k] for k in ("kind", "title", "text", "refs")}
        out = (await call("PUT", f"/kbs/{st.kb.id}/lesson/{x['id']}", body)).json()
    assert out["lesson_ready"] and out["tested"] and out["status"] == "PUBLISHED"
    assert (await read(st)).status_code == 200
    async with UnitOfWork() as s:
        logs = list(await s.scalars(select(AuditLog).where(AuditLog.action.like("rul.lesson.%"))))
    assert {x.action for x in logs} == {"rul.lesson.draft", "rul.lesson.save"}
    assert not any("灯塔" in str(x.after) or "示例讲稿" in str(x.after) for x in logs)


async def test_basis_changes_need_confirming(st: Setup):
    """AC-10：改小节（含合并小节）、改补丁卡、删补丁卡，引用它的段落退回待确认。"""
    kb_id = await tested(st)
    await add(kb_id)

    async def waiting() -> dict[str, str]:
        rows = (await call("GET", f"/kbs/{kb_id}")).json()["lesson"]
        return {x["kind"]: x["note"] for x in rows if not x["confirmed"]}

    r = await call("PUT", f"/kbs/{kb_id}/sections/S05", {"title": "结束一", "text": "弃到 5 张。"})
    assert r.status_code == 200, r.text
    assert await waiting() == {"END": "CHANGED"}
    r = await call("DELETE", f"/kbs/{kb_id}/patches/P01")
    rows = {x["kind"]: x for x in r.json()["lesson"]}
    assert rows["PITFALL"]["refs"] == ["S03"] and not rows["PITFALL"]["confirmed"]
    assert await waiting() == {"END": "CHANGED", "PITFALL": "CHANGED"}


async def test_who_and_what_can_be_edited(st: Setup):
    """AC-11：没有权限 403；已退役 409；依据不存在或待确认 422；最多 15 段。"""
    path = f"/kbs/{st.kb.id}/lesson"
    assert (await call("POST", path, STEPS[0], by=CLERK)).status_code == 403
    for ref in ("S99", "P03"):
        r = await call("POST", path, STEPS[0] | {"refs": [ref]})
        assert (r.status_code, r.json()["code"]) == (422, "RUL_KB_REF")
    await add(st.kb.id, [STEPS[1]] * 15)
    assert (await call("POST", path, STEPS[0])).json()["code"] == "RUL_LESSON_MAX"
    async with UnitOfWork() as s:
        (await s.get(RuleKb, st.kb.id)).status = "RETIRED"
    assert (await call("POST", path, STEPS[0])).json()["code"] == "RUL_KB_RETIRED"


async def test_copy_and_delete(st: Setup):
    """AC-12：复制时带上讲稿和确认状态；删草稿时一起删；发布不要求有讲稿。"""
    await add(st.kb.id)
    new = (await call("POST", f"/kbs/{st.kb.id}/copy")).json()["id"]
    assert (await call("GET", f"/kbs/{new}")).json()["lesson_ready"]
    assert (await call("DELETE", f"/kbs/{new}")).status_code < 300
    async with UnitOfWork() as s:
        left = await s.scalar(select(func.count()).where(RuleLessonStep.kb_id == uuid.UUID(new)))
    assert left == 0
    plain = await tested(st)
    await review_all(plain)
    assert (await call("POST", f"/kbs/{plain}/publish")).status_code == 200


def test_program_checks():
    """AC-08：没有依据、太长的不要；数字对不上的写明；按种类排好。"""
    texts = {"S1": "每回合最多装 3 箱", "S2": "集齐 5 座灯塔"}

    def one(**kw: Any) -> dict[str, Any]:
        return {"kind": "GOAL", "title": "目标", "text": "集齐 5 座", "refs": ["S2"]} | kw

    got = drafting.lesson(
        {
            "steps": [
                one(kind="TURN", text="最多装 4 箱\n\n  再出发", refs=["S1"]),
                one(),
                one(refs=["S9"]),
                one(kind="BGM"),
                one(text="长" * 401),
            ]
        },
        texts,
    )
    assert [(x.kind, x.note) for x in got] == [("GOAL", None), ("TURN", "NUMBER")]
    assert got[1].text == "最多装 4 箱\n再出发"
    reply = {"results": [{"n": 1, "ok": True}, {"n": 2, "ok": False, "reason": "漏了条件"}]}
    assert drafting.objections(reply, 3) == [None, "漏了条件", "UNSURE"]


async def test_draft_notes_and_failure(st: Setup, monkeypatch):
    """AC-08：独立核对有意见的留下并写明原因；一段都没有时任务失败，旧讲稿不动。"""
    await add(st.kb.id)
    real = mock_build.reply

    def fail(system: str, user: str) -> Any:
        return {"steps": []} if '{"steps":[' in user else real(system, user)

    monkeypatch.setattr(mock_build, "reply", fail)

    async def run() -> dict[str, Any]:
        async def quiet(n: int, text: str) -> None: ...

        async with UnitOfWork() as s:
            bid = await build.start_lesson(s, st.kb.id, actor=MANAGER)
        return await build.run(bid, MANAGER, quiet)

    with pytest.raises(build.BuildStop, match="NO_LESSON"):
        await run()
    assert (await read(st)).status_code == 200

    def doubt(system: str, user: str) -> Any:
        if user.startswith(compose.VERIFY):
            return {"results": [{"n": 1, "ok": False, "reason": "漏了例外"}]}
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", doubt)
    assert (await run())["lesson"] == 6
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()["lesson"]
    assert out[0]["note"] == "漏了例外" and out[1]["note"] == "UNSURE"
