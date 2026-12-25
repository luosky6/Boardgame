"""发布前测试命令（S24a-AC-15 的判定逻辑；真实模型不进 CI）。"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.db import UnitOfWork
from app.rul.adapters.llm import mock
from app.rul.models import RuleKb
from app.rul.service import evaluate
from tests.rul.helpers import STORM, setup


def _row(i: int, kind: str, grade: str, run: int = 1) -> dict[str, Any]:
    return {"id": str(i), "run": run, "kind": kind, "grade": grade}


def _rows(**bad: str) -> list[dict[str, Any]]:
    kinds = ["PITFALL"] * 10 + ["NORMAL"] * 10 + ["NONE"] * 10
    return [_row(i, k, bad.get(f"q{i}", "RIGHT")) for i, k in enumerate(kinds)]


def _passed(rows: list[dict[str, Any]]) -> bool:
    return evaluate.summarize({"engine": "e", "rows": rows}).passed


def test_thresholds():
    assert _passed(_rows())
    assert _passed(_rows(q0="MISS", q10="WRONG", q20="MISS"))  # 普通题 9/10
    assert not _passed(_rows(q10="WRONG", q11="MISS"))  # 普通题 8/10
    assert not _passed(_rows(q0="WRONG"))
    assert not _passed(_rows(q20="WRONG"))
    assert not _passed(_rows(q0="BROKEN"))
    assert not _passed(_rows()[:25])  # 不足 30 题
    assert not _passed([*_rows(), _row(0, "PITFALL", "WRONG", run=2)])  # 取最差一次
    with pytest.raises(SystemExit):
        _passed(_rows(q3=""))


async def test_eval_uses_real_pipeline_and_stops_at_cap(tmp_path: Path):
    st = await setup()
    mock.reset()
    mock.replies = [STORM, {"reason": "NOT_IN_RULES"}, {"reason": "NOT_IN_RULES"}]
    qs, out = tmp_path / "q.json", tmp_path / "out.json"
    qs.write_text(
        json.dumps(
            [
                {"id": "1", "kind": "NORMAL", "question": "碰到风暴怎样", "sections": ["S04"]},
                {"id": "2", "kind": "NONE", "question": "货物可以卖掉吗", "sections": []},
            ]
        )
    )
    await evaluate.run(st.kb.id, qs, out, 1.0, 1)
    rows = json.loads(out.read_text())["rows"]
    assert [(r["reason"], r["fallback"], len(r["raw"])) for r in rows] == [
        ("ANSWERED", False, 1),
        ("NOT_IN_RULES", True, 2),
    ]
    assert rows[0]["hit"]
    mock.reset()
    await evaluate.run(st.kb.id, qs, tmp_path / "none.json", 0.01, 1)
    assert mock.calls == []  # 上限太低，一题都不跑

    data = json.loads(out.read_text())
    for r in data["rows"]:
        r["grade"] = "RIGHT"
    out.write_text(json.dumps(data))
    await evaluate.grade(st.kb.id, [out])
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, st.kb.id)
        assert kb is not None and kb.eval_result is not None
        assert kb.eval_result["passed"] is False  # 题数不够
