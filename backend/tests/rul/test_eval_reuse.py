"""少看答案的测试命令：模型初判、合并结果、用测试结果预答（S34-AC-08、S34-AC-09、S34-AC-10）。"""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, update

from app.core.db import UnitOfWork
from app.rul.adapters.llm import LlmError, mock
from app.rul.models import QaMessage, RuleKb, RulePatch
from app.rul.service import evaluate, prefill
from app.rul.service.retrieval import clear_cache
from tests.rul.helpers import QUESTIONS, Setup, ask
from tests.rul.test_whole import NOTHING, _clean, last, new_format, says  # noqa: F401

COMMON = "风暴后退几格"


def _q(id: str, question: str, kind: str = "NORMAL", expect: str = "后退 4 格") -> dict[str, Any]:
    return {"id": id, "kind": kind, "question": question, "expect": expect, "sections": ["S04"]}


def _load(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text())["rows"]


def _fill(path: Path, grade: str = "RIGHT", only: str | None = None) -> None:
    data = json.loads(path.read_text())
    for r in data["rows"]:
        if only is None or r["id"] == only:
            r["grade"] = grade
    path.write_text(json.dumps(data))


async def _eval(
    st: Setup, tmp: Path, name: str, qs: list[dict[str, Any]], replies: list[Any], **kw: Any
) -> Path:
    source, out = tmp / f"q-{name}.json", tmp / f"r-{name}.json"
    source.write_text(json.dumps(qs))
    mock.replies = replies
    await evaluate.run(st.kb.id, source, out, 5.0, 1, **kw)
    return out


async def _change_book(st: Setup) -> None:
    async with UnitOfWork() as s:
        await s.execute(
            update(RulePatch).where(RulePatch.kb_id == st.kb.id).values(text="停靠费改为 9 枚。")
        )
    clear_cache()


def _verdicts(*grades: str) -> dict[str, Any]:
    rows = [{"n": n, "grade": g, "note": "理由"} for n, g in enumerate(grades, start=1)]
    return {"results": rows}


async def test_ac08_judge_leaves_the_risky_ones_to_people(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    st = await new_format()
    qs = [
        _q("p", "易错的风暴", "PITFALL"),
        _q("x", "没有标准答案的风暴", expect=""),
        *(_q(f"n{i}", f"第 {i} 种风暴") for i in range(6)),
        _q("none", "能不能退货", "NONE", "规则没写"),
        _q("made", "能不能换船", "NONE", "规则没写"),
        _q("lost", "风暴有多大"),
    ]
    out = await _eval(
        st, tmp_path, "a", qs, [*(says() for _ in range(8)), NOTHING, says(), NOTHING]
    )
    # 送去判的 7 题：易错点和 6 道普通题，每批 5 题
    mock.calls.clear()
    mock.replies = [
        _verdicts("RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
        _verdicts("RIGHT", "WRONG"),
    ]
    mock.replies[0]["results"][4]["note"] = "标准答案和原文矛盾"
    capsys.readouterr()
    await evaluate.judge(st.kb.id, out, 5.0)
    assert len(mock.calls) == 2
    rows = {r["id"]: r for r in _load(out)}
    assert rows["n5"]["model_grade"] == "WRONG"
    for left in ("p", "x", "n3", "n5", "made", "lost"):
        assert rows[left]["grade"] == ""
    good = [r for r in rows.values() if r["id"] in {"n0", "n1", "n2", "n4", "none"}]
    assert sorted(r["grade"] for r in good) == ["", "", "", "RIGHT", "RIGHT"]  # 抽查 3 题
    text = capsys.readouterr().out
    assert "要人看 9 次" in text and "没有标准答案的风暴" in text
    with pytest.raises(SystemExit, match="还没有判分"):
        await evaluate.grade(st.kb.id, [out])


async def test_ac08_judge_stops_at_the_cap_and_survives_bad_replies(tmp_path: Path):
    st = await new_format()
    qs = [_q(str(i), f"第 {i} 种风暴") for i in range(12)]
    out = await _eval(st, tmp_path, "a", qs, [says() for _ in qs])
    mock.calls.clear()
    await evaluate.judge(st.kb.id, out, 0.0001)
    assert mock.calls == [] and all(r["grade"] == "" for r in _load(out))
    mock.replies = [LlmError("断开", billable=False), "不是 JSON", _verdicts("RIGHT", "RIGHT")]
    await evaluate.judge(st.kb.id, out, 5.0)
    assert sum(r.get("model_grade") == "RIGHT" for r in _load(out)) == 2
    # 接着判只送还没有初判的
    mock.calls.clear()
    mock.replies = [_verdicts(*["RIGHT"] * 5), _verdicts(*["RIGHT"] * 5)]
    await evaluate.judge(st.kb.id, out, 5.0)
    assert len(mock.calls) == 2
    await _change_book(st)
    with pytest.raises(SystemExit, match="改过了"):
        await evaluate.judge(st.kb.id, out, 5.0)


async def test_ac09_tested_answers_become_ready_answers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    st = await new_format()
    n = len(QUESTIONS)
    out = await _eval(st, tmp_path, "a", [], [says() for _ in range(n)], common=True)
    rows = _load(out)
    assert [r["question"] for r in rows] == [q["text"] for q in QUESTIONS]
    _fill(out)
    wrong = next(r for r in rows if r["question"] != COMMON)
    _fill(out, "WRONG", only=wrong["id"])
    mock.calls.clear()
    assert await prefill.run(st.kb.id, 5_000_000, [out]) == 0
    assert mock.calls == []
    assert f"测试没答对，不预答：{wrong['question']}" in capsys.readouterr().out
    got = await ask(st, COMMON)
    msg = await last()
    assert mock.calls == [] and msg.reused and msg.cost_micro == 0
    tested = next(r for r in rows if r["question"] == COMMON)
    assert (got.conclusion, got.answer, got.cites) == (
        tested["conclusion"],
        tested["answer"],
        tested["cites"],
    )
    # 再跑一次不重复存
    async with UnitOfWork() as s:
        before = await s.scalar(select(func.count()).select_from(QaMessage))
    await prefill.run(st.kb.id, 5_000_000, [out])
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(QaMessage)) == before


async def test_ac09_answers_from_another_version_or_ungraded_are_not_used(tmp_path: Path):
    st = await new_format()
    n = len(QUESTIONS)
    out = await _eval(st, tmp_path, "a", [], [says() for _ in range(n)], common=True)
    mock.calls.clear()
    mock.replies = [says() for _ in range(n)]
    _fill(out, "")
    await prefill.run(st.kb.id, 5_000_000, [out])
    assert len(mock.calls) == n
    _fill(out)
    async with UnitOfWork() as s:
        await s.execute(update(QaMessage).values(engine="old/w0"))
    await _change_book(st)
    mock.calls.clear()
    mock.replies = [says() for _ in range(n)]
    await prefill.run(st.kb.id, 5_000_000, [out])
    assert len(mock.calls) == n


async def test_ac10_merge_takes_the_later_result(tmp_path: Path):
    st = await new_format()
    fixed = [
        *(_q(f"p{i}", f"易错 {i}", "PITFALL") for i in range(5)),
        *(_q(f"z{i}", f"没写 {i}", "NONE", "规则没写") for i in range(5)),
    ]
    normal = [_q(f"n{i}", f"普通 {i}") for i in range(20)]
    answers = [*(says() for _ in range(5)), *(NOTHING for _ in range(5))]
    old = await _eval(st, tmp_path, "a", fixed + normal, [*answers, *(says() for _ in normal)])
    _fill(old)
    _fill(old, "WRONG", only="p0")
    await _change_book(st)
    with pytest.raises(SystemExit, match="p0"):
        await evaluate.grade(st.kb.id, [old])
    new = await _eval(st, tmp_path, "b", fixed, [*answers])
    _fill(new)
    await evaluate.grade(st.kb.id, [old, new])
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, st.kb.id)
        assert kb is not None and kb.eval_result is not None
        assert kb.eval_result["passed"] and kb.eval_result["counts"]["carried"] == 20
    data = json.loads(new.read_text())
    new.write_text(json.dumps(data | {"engine": "other/w1"}))
    with pytest.raises(SystemExit, match="不能合并"):
        evaluate.merge([old, new])


def test_ac10_wrong_common_question_is_withheld_but_does_not_block():
    rows = [
        *({"id": f"p{i}", "kind": "PITFALL", "grade": "RIGHT"} for i in range(5)),
        *({"id": f"z{i}", "kind": "NONE", "grade": "RIGHT"} for i in range(5)),
        *({"id": f"n{i}", "kind": "NORMAL", "grade": "RIGHT"} for i in range(20)),
        {"id": "C1", "kind": "PITFALL", "grade": "WRONG", "common": True},
        {"id": "C2", "kind": "PITFALL", "grade": "RIGHT", "common": True},
    ]
    got = evaluate.summarize({"engine": "x", "rows": rows})
    assert got.passed and got.counts["common"] == {"WRONG": 1, "RIGHT": 1}
    assert got.counts["not_right"] == {"C1": "WRONG"}
    # 正式题里的易错点仍要零错误；常问问题不能凑够 30 题
    rows[0]["grade"] = "WRONG"
    assert not evaluate.summarize({"engine": "x", "rows": rows}).passed
    rows[0]["grade"] = "RIGHT"
    assert not evaluate.summarize({"engine": "x", "rows": rows[1:]}).passed
