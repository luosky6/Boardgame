"""发布前测试（rules-assistant §7、plan §8）。命令行调用，结果文件含规则原文，只留在本机。

测试题：[{"id","kind","question","sections":[...],"expect"}]
- kind：PITFALL 易错点 / NORMAL 普通题 / NONE 规则没写或与规则无关
- sections：答案所在的小节或补丁卡，命中任意一个就算检索到

判分由人填到结果文件的 grade：RIGHT 答对 / WRONG 答错或编造 / MISS 没找到 / BROKEN 测试自身出错。
"""

import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from app.core import db
from app.core.errors import NotFound
from app.plt.service.llm_price import LlmPrice
from app.rul.adapters import embedder as embedders
from app.rul.adapters import llm as llms
from app.rul.adapters.llm import LlmReply
from app.rul.models import RuleKb
from app.rul.schemas import EvalResult, RulSettings
from app.rul.service import kb as kbs
from app.rul.service import whole
from app.rul.service.answer import check
from app.rul.service.ask import answer_once, engine_name
from app.rul.service.retrieval import load_index
from app.rul.service.texts import redact

MICRO = 1_000_000
# 一题最坏的费用：检索一次加整本一次且都没命中缓存
WORST_MICRO = 90_000
NORMAL_RIGHT = 0.9
GRADES = ("RIGHT", "WRONG", "MISS", "BROKEN")


class _Recorder:
    """记下模型的原始输出，便于区分"模型答错"和"被后端检查拦下"。"""

    def __init__(self, inner: llms.RulesLlm) -> None:
        self.inner, self.name = inner, inner.name
        self.replies: list[LlmReply] = []

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = llms.MAX_OUTPUT_TOKENS,
        timeout: float = llms.TIMEOUT_SECONDS,
        effort: llms.Effort | None = None,
    ) -> LlmReply:
        reply = await self.inner.complete(
            system, user, max_tokens=max_tokens, timeout=timeout, effort=effort
        )
        self.replies.append(reply)
        return reply


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


async def run(kb_id: uuid.UUID, questions: Path, out: Path, max_yuan: float, runs: int) -> None:
    async with db.UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None:
            raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
        index = await load_index(s, kb)
    conf, price = RulSettings(), LlmPrice(off_peak_percent=100)  # 一律按高峰价，只会偏高
    worst = whole.max_cost(price, whole.system_prompt(index), "") if index.whole else WORST_MICRO
    spent = 0
    rows: list[dict[str, Any]] = []
    # 同一题连着问几次，后几次能用上平台缓存，便宜得多
    asked = [(q, n) for q in _load(questions) for n in range(1, runs + 1)]
    for q, n in asked:
        if spent + worst > max_yuan * MICRO:
            print(f"接近 {max_yuan} 元上限，停在第 {len(rows)} 题")
            break
        rec = _Recorder(llms.rules_llm())
        got, cost, fallback, failed = await answer_once(conf, price, index, q["question"], rec)
        spent += cost
        found = index.search(redact(q["question"]), embedders.text_embedder())
        # 同一份输出再按"不要求引文"检查一次，看引文核对拦下了多少（T02）
        material = list(index.docs.values()) if fallback or not found else found
        loose = (
            check(rec.replies[-1].text, material, q["question"], require_quote=False)
            if rec.replies and not index.whole
            else got
        )
        rows.append(
            q
            | {
                "run": n,
                "hit": bool(set(q["sections"]) & {d.code for d in found}),
                "reason": got.reason,
                "conclusion": got.conclusion,
                "answer": got.answer,
                "details": [list(d) for d in got.details],
                "cites": [c.label for c in got.cites],
                "inferred": got.inferred,
                "fallback": fallback,
                "loose_reason": loose.reason,
                "raw": [r.text for r in rec.replies],
                "tokens": [[r.tokens_in, r.tokens_cached, r.tokens_out] for r in rec.replies],
                "cost_micro": cost,
                "grade": "BROKEN" if failed else "",
            }
        )
        data = {"engine": engine_name(kb.format), "spent_micro": spent, "rows": rows}
        out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"{len(rows)} 次提问，兜底 {sum(r['fallback'] for r in rows)}，"
        f"出错 {sum(r['grade'] == 'BROKEN' for r in rows)}，按高峰价约 {spent / MICRO:.4f} 元"
    )


def compare(a: Path, b: Path) -> None:
    left = {(r["id"], r["run"]): r for r in _load(a)["rows"]}
    for r in _load(b)["rows"]:
        old = left.get((r["id"], r["run"]))
        if old and (old["reason"], old["grade"]) != (r["reason"], r["grade"]):
            print(r["id"], f"{old['reason']}/{old['grade']} → {r['reason']}/{r['grade']}")


def summarize(data: dict[str, Any]) -> EvalResult:
    """每题取几次里最差的一次；"没找到"不算答对，也不算答错。"""
    order = {g: i for i, g in enumerate(("RIGHT", "MISS", "WRONG", "BROKEN"))}
    worst: dict[str, tuple[str, str]] = {}
    for r in data["rows"]:
        if r["grade"] not in GRADES:
            raise SystemExit(f"第 {r['id']} 题还没有判分")
        old = worst.get(r["id"])
        if old is None or order[r["grade"]] > order[old[1]]:
            worst[r["id"]] = (r["kind"], r["grade"])
    return verdict(worst, data["engine"])


def verdict(worst: dict[str, tuple[str, str]], engine: str) -> EvalResult:
    """按门槛（rules-assistant §7）算是否达标。worst：题号 → (类型, 判定)。"""
    counts: dict[str, Counter[str]] = {k: Counter() for k in ("PITFALL", "NORMAL", "NONE")}
    for kind, g in worst.values():
        counts[kind][g] += 1
    normal = counts["NORMAL"]
    passed = (
        len(worst) >= 30
        and all(c.total() for c in counts.values())
        and not any(c["BROKEN"] for c in counts.values())
        and counts["PITFALL"]["WRONG"] == 0
        and counts["NONE"]["WRONG"] == 0
        and normal["RIGHT"] >= NORMAL_RIGHT * normal.total()
    )
    bad = {k: v for k, (_, v) in worst.items() if v != "RIGHT"}
    return EvalResult(
        passed=passed,
        engine=engine,
        counts={k: dict(c) for k, c in counts.items()} | {"not_right": bad},
    )


async def grade(kb_id: uuid.UUID, results: Path) -> None:
    result = summarize(_load(results))
    async with db.UnitOfWork() as s:
        await kbs.record_eval(s, kb_id, result)
    print("达标" if result.passed else "没有达标", result.counts)
