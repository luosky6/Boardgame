"""S24c 规则库维护：核对草稿、复核、发布、反馈。直接写入测试结果，不走建库。"""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.plt.models import AuditLog
from app.rul.adapters.llm import mock
from app.rul.models import QaMessage, RuleKb, RuleSection, RuleTest
from app.rul.schemas import RuleFeedbackIn
from app.rul.service import ask as service
from app.rul.service import kb as kbs
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import Setup, ask, kb_file, setup

KBS = "/api/v1/rul/kbs"


@pytest.fixture
async def st() -> Setup:
    out = await setup()
    yield out
    mock.reset()


async def call(method: str, path: str, body: Any = None, by: Any = MANAGER) -> Any:
    async with client(by) as c:
        return await c.request(
            method, "/api/v1/rul" + path, json=body, headers={"Idempotency-Key": str(new_id())}
        )


def answer(reason: str = "ANSWERED") -> dict[str, Any]:
    return {"reason": reason, "conclusion": "是", "answer": "可以", "details": [], "cites": []}


async def tested(st: Setup, *, wrong: int = 0) -> str:
    """一份测过的草稿：10 易错点、15 普通、5 没写到；前 wrong 道易错点初判为答错。"""
    kinds = ["PITFALL"] * 10 + ["NORMAL"] * 15 + ["NONE"] * 5
    async with UnitOfWork() as s:
        kb = await kbs.import_kb(s, kb_file(st.edition.code), actor=MANAGER)
        for i, kind in enumerate(kinds, start=1):
            s.add(
                RuleTest(
                    id=new_id(),
                    kb_id=kb.id,
                    position=i,
                    kind=kind,
                    question=f"第 {i} 个问题",
                    expect="答案",
                    refs=[] if kind == "NONE" else ["S01"],
                    answers=[answer()],
                    model_grade="WRONG" if i <= wrong else "RIGHT",
                )
            )
        await s.flush()
        await kbs.refresh_eval(s, kb, service.engine_name())
        kb.tested_revision = kb.revision
        return str(kb.id)


async def get(kb_id: str) -> dict[str, Any]:
    r = await call("GET", f"/kbs/{kb_id}")
    assert r.status_code == 200, r.text
    return r.json()


async def review_all(kb_id: str, **grades: str) -> None:
    for t in (await get(kb_id))["tests"]:
        if t["must_review"]:
            grade = grades.get(f"p{t['position']}")
            r = await call("PUT", f"/kbs/{kb_id}/tests/{t['id']}/review", {"grade": grade})
            assert r.status_code == 200, r.text


async def test_only_managers(st: Setup):
    """AC-13"""
    kb = str(st.kb.id)
    for method, path in [
        ("GET", "/kbs"),
        ("GET", f"/kbs/{kb}"),
        ("POST", f"/kbs/{kb}/publish"),
        ("GET", "/feedback"),
    ]:
        assert (await call(method, path, by=CLERK)).status_code == 403


async def test_publish_needs_every_review(st: Setup):
    """AC-09、AC-10：易错点题都看过才能发布；发布后旧版退役。"""
    kb = await tested(st)
    d = await get(kb)
    assert (d["to_review"], d["blockers"], d["passed"]) == (10, ["REVIEW"], True)
    r = await call("POST", f"/kbs/{kb}/publish")
    assert r.status_code == 409 and r.json()["code"] == "RUL_KB_REVIEW"
    await review_all(kb)
    r = await call("POST", f"/kbs/{kb}/publish")
    assert r.status_code == 200 and r.json()["status"] == "PUBLISHED"
    assert (await get(str(st.kb.id)))["status"] == "RETIRED"
    assert (await call("POST", f"/kbs/{kb}/publish")).status_code == 409


async def test_staff_grade_wins(st: Setup):
    """AC-09：模型判错的店长可以改判；店长判错的也挡住发布。改判记审计。"""
    kb = await tested(st, wrong=1)
    d = await get(kb)
    assert set(d["blockers"]) == {"REVIEW", "NOT_PASSED"}
    await review_all(kb)
    assert (await get(kb))["blockers"] == ["NOT_PASSED"]
    first = d["tests"][0]["id"]
    r = await call("PUT", f"/kbs/{kb}/tests/{first}/review", {"grade": "RIGHT"})
    assert r.json()["blockers"] == [] and r.json()["passed"] is True
    second = d["tests"][1]["id"]
    r = await call("PUT", f"/kbs/{kb}/tests/{second}/review", {"grade": "WRONG"})
    assert r.json()["blockers"] == ["NOT_PASSED"]
    async with UnitOfWork() as s:
        n = await s.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "rul.kb.review")
        )
    assert n == 12


async def test_broken_cannot_be_overruled(st: Setup):
    kb = await tested(st)
    async with UnitOfWork() as s:
        t = await s.scalar(
            select(RuleTest).where(RuleTest.kb_id == uuid.UUID(kb), RuleTest.position == 12)
        )
        t.model_grade = "BROKEN"
    r = await call("PUT", f"/kbs/{kb}/tests/{t.id}/review", {"grade": "RIGHT"})
    assert r.status_code == 409
    assert (await get(kb))["blockers"] == ["BROKEN"]


async def test_any_edit_voids_the_test(st: Setup):
    """AC-11：改内容后要重新测试；合并版小节跟着更新；被取代的原文不能改没。"""
    kb = await tested(st)
    await review_all(kb)
    r = await call("PUT", f"/kbs/{kb}/sections/S05", {"title": "结束一", "text": "先弃到 7 张。"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["blockers"] == ["NOT_TESTED"] and not d["tested"]
    whole = next(x for x in d["sections"] if x["code"] == "S07")
    assert whole["text"] == "先弃到 7 张。\n然后补满市场的 8 个空位。"
    assert (await call("POST", f"/kbs/{kb}/publish")).status_code == 409
    one = d["tests"][0]["id"]
    assert (await call("PUT", f"/kbs/{kb}/tests/{one}/review", {})).status_code == 409
    r = await call("PUT", f"/kbs/{kb}/sections/S03", {"title": "停靠费", "text": "付 3 枚。"})
    assert r.status_code == 422 and r.json()["code"] == "RUL_KB_SUPERSEDED"


async def test_patches(st: Setup):
    """AC-10：确认、改、新增、删除补丁卡。"""
    kb = await tested(st)
    body = {"kind": "PITFALL", "text": "最多 3 箱", "basis": "第 2 页", "sections": ["S02"]}
    d = (await call("PUT", f"/kbs/{kb}/patches/P03", body)).json()
    p = next(x for x in d["patches"] if x["code"] == "P03")
    assert (p["status"], p["text"]) == ("STAFF", "最多 3 箱")
    d = (await call("POST", f"/kbs/{kb}/patches", body | {"kind": "UNCLEAR"})).json()
    assert ("P001", "UNCLEAR") in [(x["code"], x["status"]) for x in d["patches"]]
    r = await call("POST", f"/kbs/{kb}/patches", body | {"sections": ["S99"]})
    assert r.status_code == 422
    d = (await call("DELETE", f"/kbs/{kb}/patches/P01")).json()
    assert "P01" not in [x["code"] for x in d["patches"]]
    # 只以这张卡为依据的常问问题一起删
    assert "停靠费是多少" not in [q["text"] for q in d["questions"]]


async def test_synonyms_and_questions(st: Setup):
    kb = await tested(st)
    r = await call(
        "PUT", f"/kbs/{kb}/synonyms", {"synonyms": [{"aliases": ["靠岸费"], "term": "停靠费"}]}
    )
    assert r.json()["synonyms"] == [{"aliases": ["靠岸费"], "term": "停靠费"}]
    qs = [{"text": "怎么赢", "kind": "NORMAL", "refs": ["S01"]}]
    r = await call("PUT", f"/kbs/{kb}/questions", {"questions": qs})
    assert [q["text"] for q in r.json()["questions"]] == ["怎么赢"]
    qs[0]["refs"] = ["S99"]
    assert (await call("PUT", f"/kbs/{kb}/questions", {"questions": qs})).status_code == 422


async def test_published_is_read_only_but_can_be_copied(st: Setup):
    """AC-11：已发布的不能直接改；复制成草稿带着内容，不带测试结果。"""
    live = str(st.kb.id)
    body = {"title": "目标", "text": "随便"}
    assert (await call("PUT", f"/kbs/{live}/sections/S01", body)).status_code == 409
    assert (await call("DELETE", f"/kbs/{live}")).status_code == 409
    r = await call("POST", f"/kbs/{live}/copy")
    assert r.status_code == 200, r.text
    assert "sections" not in r.json()  # 幂等记录里不留原文
    new = await get(r.json()["id"])
    old = await get(live)
    assert new["status"] == "DRAFT" and new["version_no"] == 2 and not new["tested"]
    for key in ("sections", "patches", "synonyms", "questions", "sources"):
        assert new[key] == old[key]
    assert (await call("DELETE", f"/kbs/{new['id']}")).status_code == 204
    async with UnitOfWork() as s:
        gone = uuid.UUID(new["id"])
        assert await s.get(RuleKb, gone) is None
        left = select(func.count()).select_from(RuleSection).where(RuleSection.kb_id == gone)
        assert await s.scalar(left) == 0


async def test_tests_add_and_drop(st: Setup):
    """删题至少留 30 道，也会让测试作废。"""
    kb = await tested(st)
    one = (await get(kb))["tests"][0]["id"]
    r = await call("DELETE", f"/kbs/{kb}/tests/{one}")
    assert r.status_code == 409 and r.json()["code"] == "RUL_TEST_MIN"
    t = {"kind": "NORMAL", "question": "能装几箱", "expect": "3 箱", "refs": ["S02"]}
    d = (await call("POST", f"/kbs/{kb}/tests", t)).json()
    assert len(d["tests"]) == 31 and d["blockers"] == ["NOT_TESTED"]
    assert (await call("POST", f"/kbs/{kb}/tests", t | {"refs": []})).status_code == 422
    d = (await call("DELETE", f"/kbs/{kb}/tests/{one}")).json()
    assert len(d["tests"]) == 30


async def _bad_answer(st: Setup) -> str:
    mock.replies = [{"reason": "NOT_IN_RULES"}, {"reason": "NOT_IN_RULES"}]
    msg = await ask(st, "一回合能装几箱货")
    async with UnitOfWork() as s:
        await service.feedback(
            s, msg.id, RuleFeedbackIn(helpful=False, reason=None), principal=st.alice
        )
    return str(msg.id)


async def test_feedback_becomes_test(st: Setup):
    """AC-12：反馈不显示提问人；加入测试题时自动建草稿；处理过的不能再处理。"""
    mid = await _bad_answer(st)
    r = await call("GET", "/feedback")
    (row,) = r.json()
    assert row["id"] == mid and row["question"] == "一回合能装几箱货"
    assert not {"customer_id", "actor_id", "session_id"} & set(row)
    t = {"kind": "PITFALL", "question": "一回合能装几箱货", "expect": "3 箱", "refs": ["S02"]}
    r = await call("POST", f"/feedback/{mid}", {"test": t})
    assert r.status_code == 200, r.text
    d = await get(r.json()["kb_id"])
    assert d["status"] == "DRAFT" and [x["question"] for x in d["tests"]] == [t["question"]]
    assert (await call("GET", "/feedback")).json() == []
    assert (await call("POST", f"/feedback/{mid}", {})).status_code == 409


async def test_feedback_dismissed(st: Setup):
    mid = await _bad_answer(st)
    r = await call("POST", f"/feedback/{mid}", {})
    assert r.status_code == 200 and r.json() == {"kb_id": None}
    async with UnitOfWork() as s:
        msg = await s.get(QaMessage, uuid.UUID(mid))
        assert msg.handled == "DISMISSED" and msg.handled_at <= clock.now()
    assert (await call("POST", f"/feedback/{new_id()}", {})).status_code == 404
