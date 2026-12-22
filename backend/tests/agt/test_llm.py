"""S27a T03：DeepSeek 函数调用的格式转换和出错处理（不联网，用 httpx 的模拟传输）。"""

import json

import httpx
import pytest

from app.agt.adapters.llm import (
    DeepSeekAgentLlm,
    LlmError,
    Message,
    Text,
    ToolCall,
    ToolResult,
    ToolSpec,
    from_openai,
    to_openai,
)
from app.core.config import get_settings


def test_messages_to_openai():
    msgs = [
        Message("user", (Text("有空桌吗"),)),
        Message("assistant", (Text("我查一下"), ToolCall("c1", "free_tables", {}))),
        Message("user", (ToolResult("c1", '{"free": 3}'),)),
    ]
    out = to_openai("系统", msgs)
    assert out[0] == {"role": "system", "content": "系统"}
    assert out[1] == {"role": "user", "content": "有空桌吗"}
    assert out[2]["role"] == "assistant" and out[2]["content"] == "我查一下"
    assert out[2]["tool_calls"][0]["function"] == {"name": "free_tables", "arguments": "{}"}
    assert out[3] == {"role": "tool", "tool_call_id": "c1", "content": '{"free": 3}'}


def test_reply_from_openai():
    data = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {"id": "a", "function": {"name": "prices", "arguments": "{}"}},
                        {"id": "b", "function": {"name": "game_info", "arguments": "不是 JSON"}},
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 1200, "prompt_cache_hit_tokens": 200, "completion_tokens": 30},
    }
    r = from_openai(data)
    assert [c.name for c in r.calls] == ["prices", "game_info"]
    assert r.calls[1].args == {"__invalid__": True}  # 交给工具层按参数不合法拒绝
    assert (r.tokens_in, r.tokens_cached, r.tokens_out) == (1000, 200, 30)


async def test_deepseek_request_and_errors(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "test-key")
    seen: dict[str, object] = {}

    def ok(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "好的"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    llm = DeepSeekAgentLlm(httpx.MockTransport(ok))
    spec = ToolSpec("prices", "价格", {"type": "object", "properties": {}})
    reply = await llm.step("系统", [Message("user", (Text("多少钱"),))], [spec])
    assert reply.text == "好的"
    assert seen["thinking"] == {"type": "disabled"}
    assert seen["tools"][0]["function"]["name"] == "prices"  # type: ignore[index]

    bad = DeepSeekAgentLlm(httpx.MockTransport(lambda r: httpx.Response(402, json={})))
    with pytest.raises(LlmError) as e:
        await bad.step("系统", [Message("user", (Text("x"),))], [])
    assert e.value.billable is False

    monkeypatch.setattr(get_settings(), "deepseek_api_key", "")
    with pytest.raises(LlmError):
        await llm.step("系统", [Message("user", (Text("x"),))], [])
