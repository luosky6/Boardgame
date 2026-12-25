"""发布前测试（rules-assistant §7、plan §8）。命令行调用，结果文件含规则原文，只留在本机。

测试题：[{"id","kind","question","sections":[...],"expect"}]
- kind：PITFALL 易错点 / NORMAL 普通题 / NONE 规则没写或与规则无关
- sections：答案所在的小节或补丁卡，命中任意一个就算检索到

判分填在结果文件的 grade：RIGHT 答对 / WRONG 答错或编造 / MISS 没找到 / BROKEN 测试自身出错。
judge 让模型先判一遍，易错点、判得不对的和抽查的仍由人填（S34 §6a）。
"""

import hashlib
import json
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.core.errors import NotFound
from app.plt.service.llm_price import LlmPrice, max_tokens_in
from app.rul.adapters import embedder as embedders
from app.rul.adapters import llm as llms
from app.rul.adapters.llm import LlmReply
from app.rul.models import ANSWERED, RuleKb, RuleQuestion, RuleTest
from app.rul.schemas import EvalResult, RulSettings
from app.rul.service import drafting, whole
from app.rul.service import kb as kbs
from app.rul.service.answer import Checked, Cite, check
from app.rul.service.ask import answer_once, engine_name
from app.rul.service.build import JUDGE_EACH, by_rule, judge_prompt
from app.rul.service.retrieval import KbIndex, load_index
from app.rul.service.texts import question_hash, redact

MICRO = 1_000_000
# 一题最坏的费用：检索一次加整本一次且都没命中缓存
WORST_MICRO = 90_000
NORMAL_RIGHT = 0.9
GRADES = ("RIGHT", "WRONG", "MISS", "BROKEN")
JUDGE_TOKENS, JUDGE_SECONDS = 8_000, 120  # 含思考
SAMPLE_MIN = 3  # 模型判为答对的，至少抽查几题；多的抽一成
CLASH = "矛盾"  # 判分提示词要求：标准答案和原文矛盾时在理由里说明
FIXED = ("PITFALL", "NONE")  # 每次改动后都要重测的题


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


def _hash(question: str) -> str:
    return question_hash(redact(question))


async def _common(session: AsyncSession, kb_id: uuid.UUID) -> list[dict[str, Any]]:
    """规则库的常问问题。没有标准答案，要人判；编号跟着文字走，换版本也不会对错题。"""
    q = select(RuleQuestion).where(RuleQuestion.kb_id == kb_id).order_by(RuleQuestion.position)
    return [
        {
            "id": f"C{_hash(x.text)[:8]}",
            "kind": x.kind,
            "question": x.text,
            "expect": "",
            "sections": x.refs,
            "common": True,
        }
        for x in await session.scalars(q)
    ]


async def _load_kb(kb_id: uuid.UUID) -> tuple[RuleKb, KbIndex]:
    async with db.UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None:
            raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
        return kb, await load_index(s, kb)


async def run(
    kb_id: uuid.UUID,
    questions: Path,
    out: Path,
    max_yuan: float,
    runs: int,
    *,
    common: bool = False,
) -> None:
    kb, index = await _load_kb(kb_id)
    listed = _load(questions)
    if common:
        have = {_hash(q["question"]) for q in listed}
        async with db.UnitOfWork() as s:
            extra = await _common(s, kb_id)
        listed = [*listed, *(q for q in extra if _hash(q["question"]) not in have)]
    book = whole.fingerprint(index)
    conf, price = RulSettings(), LlmPrice(off_peak_percent=100)  # 一律按高峰价，只会偏高
    worst = whole.max_cost(price, whole.system_prompt(index), "") if index.whole else WORST_MICRO
    spent = 0
    rows: list[dict[str, Any]] = []
    # 同一题连着问几次，后几次能用上平台缓存，便宜得多
    asked = [(q, n) for q in listed for n in range(1, runs + 1)]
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
                "sources": [asdict(c) for c in got.cites],
                "book": book,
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


def checked_of(row: dict[str, Any]) -> Checked:
    """结果里的一行还原成当时的回答。"""
    return Checked(
        row["reason"],
        conclusion=row["conclusion"],
        answer=row["answer"],
        details=tuple((a, b) for a, b in row["details"]),
        cites=tuple(Cite(c["code"], c["label"], tuple(c["quotes"])) for c in row["sources"]),
        inferred=row["inferred"],
    )


def _answer_of(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "reason": row["reason"],
        "conclusion": row["conclusion"],
        "answer": row["answer"],
        "details": [{"label": a, "text": b} for a, b in row["details"]],
    }


def _sampled(rows: list[dict[str, Any]]) -> set[int]:
    """抽查哪几行。按题目内容排，同一份结果每次抽到的都一样。"""
    order = sorted(
        range(len(rows)),
        key=lambda i: hashlib.sha256(f"{rows[i]['question']}{rows[i]['run']}".encode()).digest(),
    )
    return set(order[: max(SAMPLE_MIN, -(-len(rows) // 10))])


async def judge(kb_id: uuid.UUID, results: Path, max_yuan: float) -> None:
    """模型先对照标准答案判一遍。拿得准的直接填 grade，其余打印出来由人填。"""
    _, index = await _load_kb(kb_id)
    data = _load(results)
    todo = [r for r in data["rows"] if not r["grade"]]
    if any(r.get("book") != whole.fingerprint(index) for r in todo):
        raise SystemExit("规则资料或提示词改过了，这份结果不是用现在的版本测的")
    ask: list[dict[str, Any]] = []
    for r in todo:
        # 上次判到一半停下的，接着判
        if r.get("model_grade") or (r["kind"] != "NONE" and not r.get("expect")):
            continue
        if g := by_rule(r["kind"], [_answer_of(r)]):
            r["model_grade"], r["model_note"] = g
        else:
            ask.append(r)
    spent = await _judge_all(index, ask, max_yuan)
    good = [
        r
        for r in todo
        if r.get("model_grade") == "RIGHT"
        and r["kind"] != "PITFALL"
        and CLASH not in (r.get("model_note") or "")
    ]
    spot = _sampled(good)
    for i, r in enumerate(good):
        if i not in spot:
            r["grade"] = "RIGHT"
    results.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    left = [r for r in todo if not r["grade"]]
    for r in left:
        said = "。".join(x for x in (r["conclusion"], r["answer"]) if x) or r["reason"]
        note = f"{r.get('model_grade') or '没有初判'} {r.get('model_note') or ''}".strip()
        print(f"[{r['id']}#{r['run']} {r['kind']}] {r['question']}")
        print(f"   标准：{r.get('expect') or '（没有）'}\n   回答：{said}\n   初判：{note}")
    print(
        f"自动记为答对 {len(todo) - len(left)} 次，要人看 {len(left)} 次，"
        f"按高峰价约 {spent / MICRO:.4f} 元"
    )


def ready_answers(
    data: dict[str, Any], index: KbIndex, engine: str
) -> tuple[dict[str, Checked], set[str]]:
    """测试结果里能直接当预答的：(问题摘要 → 回答, 没答对的问题摘要)。

    只认现在的资料、提示词和模型测出来的，而且每一遍都判为答对。
    """
    rows: dict[str, list[dict[str, Any]]] = {}
    if data["engine"] == engine:
        for r in data["rows"]:
            if r.get("book") == whole.fingerprint(index):
                rows.setdefault(_hash(r["question"]), []).append(r)
    good, bad = {}, set()
    for key, group in rows.items():
        if any(r["grade"] not in ("RIGHT", "") for r in group):
            bad.add(key)
        elif all(r["grade"] for r in group) and group[0]["reason"] == ANSWERED:
            good[key] = checked_of(group[0])
    return good, bad


async def _judge_all(index: KbIndex, rows: list[dict[str, Any]], max_yuan: float) -> int:
    """分批初判，写进 model_grade，返回费用。没判出来的留空。"""
    price, model, spent = LlmPrice(off_peak_percent=100), llms.rules_llm(), 0
    for i in range(0, len(rows), JUDGE_EACH):
        chunk = rows[i : i + JUDGE_EACH]
        tests = [
            RuleTest(
                id=uuid.uuid4(),
                kind=r["kind"],
                question=r["question"],
                expect=r["expect"],
                refs=r["sections"],
            )
            for r in chunk
        ]
        answers = {t.id: [_answer_of(r)] for t, r in zip(tests, chunk, strict=True)}
        system, user = judge_prompt(tests, answers, index)
        worst = price.cost_micro(max_tokens_in(system, user), 0, JUDGE_TOKENS)
        if spent + worst > max_yuan * MICRO:
            print(f"接近 {max_yuan} 元上限，还有 {len(rows) - i} 次没有初判")
            break
        try:
            reply = await model.complete(
                system, user, max_tokens=JUDGE_TOKENS, timeout=JUDGE_SECONDS, effort="low"
            )
        except llms.LlmError as e:
            spent += worst if e.billable else 0
            print(f"一批初判失败：{e.reason}")
            continue
        spent += price.cost_micro(reply.tokens_in, reply.tokens_cached, reply.tokens_out)
        try:
            grades = drafting.grades(drafting.parse(reply.text, "results"), len(chunk))
        except drafting.BadReply:
            print("一批初判的格式不对")
            continue
        for r, g in zip(chunk, grades, strict=True):
            if g:
                r["model_grade"], r["model_note"] = g
    return spent


def merge(paths: Sequence[Path]) -> dict[str, Any]:
    """合并几份结果，同一题以后面的为准。"""
    rows: dict[str, list[dict[str, Any]]] = {}
    engines = set()
    for path in paths:
        data = _load(path)
        engines.add(data["engine"])
        fresh: dict[str, list[dict[str, Any]]] = {}
        for r in data["rows"]:
            fresh.setdefault(r["id"], []).append(r)
        rows |= fresh
    if len(engines) != 1:
        raise SystemExit("这几份结果用的模型或提示词不同，不能合并")
    return {"engine": engines.pop(), "rows": [r for group in rows.values() for r in group]}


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
    common: dict[str, tuple[str, str]] = {}
    for r in data["rows"]:
        if r["grade"] not in GRADES:
            raise SystemExit(f"第 {r['id']} 题还没有判分")
        into = common if r.get("common") else worst
        old = into.get(r["id"])
        if old is None or order[r["grade"]] > order[old[1]]:
            into[r["id"]] = (r["kind"], r["grade"])
    result = verdict(worst, data["engine"])
    if common:
        # 常问问题不算进门槛：答错的只是不预答（rules-assistant §7）
        result.counts["common"] = dict(Counter(g for _, g in common.values()))
        result.counts["not_right"] |= {k: g for k, (_, g) in common.items() if g != "RIGHT"}
    return result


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


async def grade(kb_id: uuid.UUID, results: Sequence[Path]) -> None:
    data = merge(results)
    result = summarize(data)
    _, index = await _load_kb(kb_id)
    book = whole.fingerprint(index)
    old = {r["id"]: r["kind"] for r in data["rows"] if r.get("book") != book}
    if stale := [i for i, kind in old.items() if kind in FIXED]:
        raise SystemExit(f"易错点和“规则没写”的题要用现在的版本重测：{'、'.join(stale)}")
    if old:
        result.counts["carried"] = len(old)
        print(f"其中 {len(old)} 题沿用以前的判分")
    async with db.UnitOfWork() as s:
        await kbs.record_eval(s, kb_id, result)
    print("达标" if result.passed else "没有达标", result.counts)
