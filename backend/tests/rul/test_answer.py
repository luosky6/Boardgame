"""表格引文、文字处理（不用数据库）：S24a-AC-03、05、06、10。"""

import json

import httpx
import pytest

from app.core.config import get_settings
from app.plt.service.llm_price import max_tokens_in
from app.rul.adapters import llm
from app.rul.service.answer import table_row, wants_teaching
from app.rul.service.texts import mark, numbers, question_hash, redact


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
    lines = text.split("\n")
    assert table_row("环球公司的板块数:6-10;股价:600", text) == lines[0]
    for bad in (
        "帝国公司的板块数：5；股价：700",
        "帝国公司的板块数：5；股价：6000",
        "帝国公司的板块数：5；第1股东分红：600",
        "可以买股票；安全的公司除外",
    ):
        assert table_row(bad, text) is None, bad


def test_token_ceiling():
    """发送前的估算：中文每字 1 个，英文每 2 个字符 1 个，只会偏高。"""
    assert max_tokens_in("规则书", "abcd") == 5
    assert max_tokens_in("") == 0
