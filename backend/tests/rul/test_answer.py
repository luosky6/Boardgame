"""检索、答案检查、文字处理（不用数据库）：S24a-AC-03、05、06、10。"""

import json
import uuid
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.plt.service.llm_price import max_tokens_in
from app.rul.adapters import llm
from app.rul.adapters.embedder import MockEmbedder
from app.rul.models import ANSWERED, NOT_IN_RULES, OFF_TOPIC, UNCLEAR
from app.rul.service.answer import check, wants_teaching
from app.rul.service.retrieval import Doc, KbIndex, split_chunks
from app.rul.service.texts import mark, numbers, question_hash, redact
from tests.rul.helpers import kb_file, reply


def index() -> KbIndex:
    f = kb_file("X")
    docs = {
        s.code: Doc(s.code, f"规则书第 {s.page} 页", s.title, s.text, covers=tuple(s.covers))
        for s in f.sections
    }
    for p in f.patches:
        if p.status != "PENDING":
            docs[p.code] = Doc(
                p.code,
                p.basis,
                "",
                p.text,
                is_patch=True,
                unclear=p.kind == "UNCLEAR",
                sections=tuple(p.sections),
                supersedes=tuple((o.section, o.text) for o in p.supersedes),
            )
    pieces = [(d.code, c) for d in docs.values() for c in split_chunks(d.title, d.text)]
    emb = MockEmbedder()
    return KbIndex(
        kb_id=uuid.uuid4(),
        name=f.name,
        embed_model=emb.name,
        docs=docs,
        synonyms=[(tuple(s.aliases), s.term) for s in f.synonyms],
        owners=[c for c, _ in pieces],
        vectors=emb.documents([t for _, t in pieces]),
    )


IDX = index()
ALL = list(IDX.docs.values())


def checked(r: object, question: str = "问题", **kw: bool):  # type: ignore[no-untyped-def]
    raw = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
    return check(raw, ALL, question, **kw)


# ---------- 检索 ----------


@pytest.mark.parametrize("embedder", [MockEmbedder(), None])
def test_synonym_and_patch_attached(embedder):  # type: ignore[no-untyped-def]
    """AC-03：用顾客的叫法问，能找到小节，并带上纠正它的勘误。"""
    got = [d.code for d in IDX.search("过路钱要给多少？", embedder)]
    assert "S03" in got and "P01" in got
    assert got.index("P01") < got.index("S03")  # 补丁在前


@pytest.mark.parametrize("tail", ["?", "？", "。", "！"])
def test_trailing_punctuation_does_not_change_results(tail: str):
    q = "过路钱要给多少"
    want = [d.code for d in IDX.search(q, MockEmbedder())]
    assert [d.code for d in IDX.search(q + tail, MockEmbedder())] == want


def test_merged_section_replaces_steps():
    got = [d.code for d in IDX.search("结束阶段的完整流程", MockEmbedder())]
    assert "S07" in got and not {"S05", "S06"} & set(got)
    assert "S07" not in IDX.full_text and "[S05]" in IDX.full_text


# ---------- 答案检查 ----------


def test_accepts_grounded_answer():
    c = checked(reply("后退 4 格。", ("S04", "所有船只后退4格，")))  # 空格、标点不同没关系
    assert c.accepted and c.reason == ANSWERED and [x.label for x in c.cites] == ["规则书第 4 页"]
    assert not c.inferred


@pytest.mark.parametrize(
    "bad",
    [
        "不是 JSON",
        '{"reason": "ANSWERED", "answer": "后退',
        "[]",
        {"reason": "ANSWERED", "answer": "后退 4 格。", "cites": []},
        {"reason": "ANSWERED", "answer": "后退 4 格。"},
        {"reason": "ANSWERED", "answer": "", "cites": [{"id": "S04", "quote": "所有船只后退"}]},
        {"reason": "ANSWERED", "answer": "后退。", "cites": ["S04"]},
        {"reason": "随便", "answer": "后退。", "cites": []},
        reply("后退 4 格。", ("S99", "所有船只后退 4 格")),  # 编号不存在
        reply("会丢货物。", ("S04", "但会丢失货物")),  # 少了"不"字
        reply("后退 4 格。", ("S02", "所有船只后退 4 格")),  # 原文有，但不在这一节
        reply("后退 4 格。", ("S04", "4 格")),  # 太短，证明不了什么
        reply("字" * 500, ("S04", "所有船只后退 4 格")),
        reply("后退 4 格。", ("S04", "所有船只后退 4 格"), conclusion=""),
        reply("后退 4 格。", ("S04", "所有船只后退 4 格"), conclusion="字" * 31),
        reply("后退 4 格。", ("S04", "所有船只后退 4 格"), conclusion=None),
        reply("后退 4 格。", ("S04", "所有船只后退 4 格"), details=[{"label": "条件"}]),
        reply("后退 4 格。", ("S04", "所有船只后退 4 格"), details="一段话"),
    ],
)
def test_rejects_unsupported(bad):  # type: ignore[no-untyped-def]
    """AC-05"""
    c = checked(bad)
    assert not c.accepted and c.reason == NOT_IN_RULES and not c.answer


def test_conclusion_and_details():
    """AC-18"""
    c = checked(
        reply(
            "所有船只都后退。",
            ("S04", "所有船只后退 4 格"),
            conclusion="后退 4 格。",
            details=[{"label": "货物", "text": "不会丢失，共 9 箱也一样。"}],
        )
    )
    assert c.accepted and c.conclusion == "后退 4 格"
    assert c.details == (("货物", "不会丢失，共 9 箱也一样。"),)
    assert c.inferred  # 详解里的数字也要核对


def test_mark_quotes_in_original_text():
    """AC-24：引文和原文只差标点、空格、全半角时也能标在原文上，且不改动原文。"""
    text = "掷出风暴时，所有船只后退 ４ 格，但不会丢失[图标:货物]。"
    shown = text.replace("[图标:货物]", "「货物」")
    out = mark(text, ["所有船只后退4格", "不会丢失货物"])
    assert "".join(t for t, _ in out) == shown
    assert [t for t, m in out if m] == ["所有船只后退 ４ 格", "不会丢失「货物"]
    assert mark(text, ["没有这句"]) == [(shown, False)]
    # 图标和前面的字重复时只显示一次，引文照样能对上
    twice = "你可以使用X标记[图标:X标记]来增加强度[图标:X]。"
    assert mark(twice, ["使用X标记X标记来增加强度X"]) == [
        ("你可以", False),
        ("使用X标记来增加强度「X", True),
        ("」。", False),
    ]


def test_rejects_conclusion_without_basis():
    """说"没有"又承认规则没写：不能当答案，要换整本再问。"""
    c = checked(reply("没有奖励，规则里没写。", ("S04", "所有船只后退 4 格")))
    assert not c.accepted


def test_superseded_text_needs_its_patch():
    """AC-03：引用被勘误取代的原文，必须同时引用勘误。"""
    old = ("S03", "支付 2 枚金币给码头主人")
    assert not checked(reply("给 2 枚金币。", old)).accepted
    assert checked(reply("给 3 枚金币。", old, ("P01", "停靠费改为 3 枚金币"))).accepted
    # 同一小节里没被取代的话不受影响
    assert checked(reply("别人的码头才要付。", ("S03", "停靠在别人的码头时"))).accepted


def test_quote_check_can_be_disabled():
    assert checked(reply("后退 4 格。", ("S04", "")), require_quote=False).accepted


def test_inferred_numbers():
    """AC-06：推算出来的数字要标出来；问题里或原文里有的不算。"""
    q = ("S03", "停靠在别人的码头时"), ("P01", "停靠费改为 3 枚金币")
    assert checked(reply("4 次一共 12 枚。", *q), "停靠 4 次要多少？").inferred
    assert not checked(reply("每次三枚。", *q)).inferred


def test_reasons():
    assert checked({"reason": "OFF_TOPIC"}).reason == OFF_TOPIC
    assert checked({"reason": "UNCLEAR"}).accepted
    known = [d for d in ALL if not d.unclear]
    c = check('{"reason": "UNCLEAR"}', known, "q")
    assert c.reason == UNCLEAR and not c.accepted


# ---------- 文字 ----------


def test_numbers():
    assert numbers("十二张、3枚、两格、二十、一个、三百零五") == {12, 3, 2, 20, 305}


def test_question_hash_ignores_only_spacing():
    assert question_hash("能装 3箱吗？") == question_hash("能装3箱吗")
    assert question_hash("3.5 格") != question_hash("35 格")
    assert question_hash("+1") != question_hash("-1")


def test_redact():
    """AC-10"""
    out = redact("我电话138-0013-8000，邮箱 a.b@example.com，证件11010119900307123X，能装3箱吗")
    assert "8000" not in out and "example" not in out and "1990" not in out
    assert out.endswith("能装3箱吗")
    assert redact("留 6 张，补 8 个，共 120 分") == "留 6 张,补 8 个,共 120 分"


def test_wants_teaching():
    assert all(wants_teaching(q) for q in ("教我们玩吧", "从头讲一遍", "怎么玩？", "完整教一下"))
    assert not any(wants_teaching(q) for q in ("风暴怎么玩", "一轮装几箱", "这张牌怎么玩出来"))
    more = ("开始初次教学", "完整教学一遍", "我想要规则教学", "进入教学模式", "教学", "再教一遍")
    more += ("新手教程", "Teach us how to play!", "start the tutorial", "最初から教えて")
    assert [q for q in more if not wants_teaching(q)] == []
    other = ("不用初次教学", "跳过教学", "教学牌怎么用", "结束教学", "再讲一遍伏击牌")
    other += ("学者怎么得分", "开始时抽几张牌", "重新洗牌吗", "学一遍要多久")
    other += ("teach me how scoring works",)
    assert [q for q in other if wants_teaching(q)] == []


# ---------- DeepSeek 适配器（假的网络层，不联网） ----------


@pytest.fixture
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "test-key")


def deepseek(handler) -> llm.DeepSeekLlm:  # type: ignore[no-untyped-def]
    return llm.DeepSeekLlm(httpx.MockTransport(handler))


async def test_deepseek_request_and_usage(api_key: None):
    seen = {}

    def ok(r: httpx.Request) -> httpx.Response:
        seen.update(json.loads(r.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}}],
                "usage": {
                    "prompt_tokens": 100,
                    "prompt_cache_hit_tokens": 60,
                    "completion_tokens": 7,
                },
            },
        )

    got = await deepseek(ok).complete("s", "u")
    assert (got.tokens_in, got.tokens_cached, got.tokens_out) == (40, 60, 7)
    assert seen["thinking"] == {"type": "disabled"} and seen["temperature"] == 0
    seen.clear()
    await deepseek(ok).complete("s", "u", effort="high")
    assert seen["thinking"] == {"type": "enabled"} and seen["reasoning_effort"] == "high"
    assert "temperature" not in seen


async def test_deepseek_errors(api_key: None):
    def slow(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    for handler, billable in (
        (slow, True),
        (lambda r: httpx.Response(402, text="余额不足"), False),
        (lambda r: httpx.Response(200, text="oops"), True),
    ):
        with pytest.raises(llm.LlmError) as e:
            await deepseek(handler).complete("s", "u")
        assert e.value.billable is billable and not e.value.busy
    for code in (429, 503):
        with pytest.raises(llm.LlmError) as e:
            await deepseek(lambda r, code=code: httpx.Response(code)).complete("s", "u")
        assert e.value.busy and not e.value.billable


async def test_deepseek_without_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "")
    with pytest.raises(llm.LlmError) as e:
        await llm.DeepSeekLlm().complete("s", "u")
    assert not e.value.billable


def test_quote_may_skip_cells_in_one_table_row():
    """表格一行里只摘几格可以；跨行拼、改数字、普通句子跳着引都不行。"""
    text = (
        "环球公司的板块数：6-10；帝国公司的板块数：5；股价：600；第1股东分红：6,000\n"
        "环球公司的板块数：11-20；帝国公司的板块数：6-10；股价：700\n"
        "可以买股票；但是每回合最多三张；安全的公司除外"
    )
    doc = Doc("S001", "规则书第 3 页", "查阅表", text)

    def ask(quote: str) -> Any:
        cites = [{"id": "S001", "quote": quote}]
        out = {"reason": "ANSWERED", "conclusion": "600 元", "answer": "每股 600 元"}
        return check(json.dumps(out | {"cites": cites}), [doc], "帝国公司 5 个板块多少钱")

    c = ask("环球公司的板块数:6-10;股价:600")
    assert c.reason == "ANSWERED"
    assert c.cites[0].quotes == (text.split("\n")[0],)
    for bad in (
        "帝国公司的板块数：5；股价：700",
        "帝国公司的板块数：5；股价：6000",
        "帝国公司的板块数：5；第1股东分红：600",
        "可以买股票；安全的公司除外",
    ):
        assert ask(bad).reason == "NOT_IN_RULES", bad


def test_token_ceiling():
    """发送前的估算：中文每字 1 个，英文每 2 个字符 1 个，只会偏高。"""
    assert max_tokens_in("规则书", "abcd") == 5
    assert max_tokens_in("") == 0
