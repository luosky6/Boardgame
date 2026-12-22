"""大模型适配器（ADR 0013，硬性规则 6）。

- mock：不联网，测试里用 `mock.replies` 排好回答；没有排好时固定回答"没找到"，
  建库的各步返回示例内容（mock_build.py）。
- deepseek：OpenAI 兼容接口；effort 为空时关闭思考，否则按强度思考（S29）。
  密钥只放环境变量 DEEPSEEK_API_KEY。

适配器自己不重试，限流（429、503）用 LlmError.busy 告诉调用方；日志只记状态和用量，不记提问和回答。
"""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx

from app.core.config import get_settings
from app.rul.adapters import mock_build

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15
MAX_OUTPUT_TOKENS = 800  # 思考的字数也算在内，要思考时调用方另给
BUSY_STATUS = (429, 503)

Effort = Literal["low", "high"]


@dataclass(frozen=True)
class LlmReply:
    text: str
    tokens_in: int  # 不含命中缓存的
    tokens_cached: int
    tokens_out: int


class LlmError(Exception):
    """billable=True：对方可能已经计费（超时、返回内容不完整），按预留的最大值计入。

    busy=True：对方限流或过载，没有计费，过一会儿可以再试。
    """

    def __init__(self, reason: str, *, billable: bool, busy: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.billable = billable
        self.busy = busy


class RulesLlm(Protocol):
    name: str

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = MAX_OUTPUT_TOKENS,
        timeout: float = TIMEOUT_SECONDS,
        effort: Effort | None = None,
    ) -> LlmReply: ...


@dataclass
class MockLlm:
    name: str = "mock"
    replies: list[Any] = field(default_factory=list)  # 字典、字符串、异常，或 (system, user) 函数
    calls: list[tuple[str, str]] = field(default_factory=list)
    efforts: list[Effort | None] = field(default_factory=list)
    on_call: Callable[[], Any] | None = None

    def reset(self) -> None:
        self.replies, self.calls, self.efforts, self.on_call = [], [], [], None

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = MAX_OUTPUT_TOKENS,
        timeout: float = TIMEOUT_SECONDS,
        effort: Effort | None = None,
    ) -> LlmReply:
        self.calls.append((system, user))
        self.efforts.append(effort)
        if self.on_call is not None:
            await self.on_call()
        if self.replies:
            reply = self.replies.pop(0)
        else:
            reply = mock_build.reply(system, user) or mock_build.NOTHING
        if callable(reply):
            reply = reply(system, user)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        return LlmReply(text, tokens_in=1000, tokens_cached=0, tokens_out=100)


class DeepSeekLlm:
    name = "deepseek-flash"
    url = "https://api.deepseek.com/chat/completions"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = MAX_OUTPUT_TOKENS,
        timeout: float = TIMEOUT_SECONDS,
        effort: Effort | None = None,
    ) -> LlmReply:
        key = get_settings().deepseek_api_key
        if not key:
            raise LlmError("没有配置 DEEPSEEK_API_KEY", billable=False)
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "thinking": {"type": "enabled" if effort else "disabled"},
            "response_format": {"type": "json_object"},
            "max_tokens": max_tokens,
        }
        # 思考时温度不起作用，不传
        body |= {"reasoning_effort": effort} if effort else {"temperature": 0}
        try:
            async with (
                asyncio.timeout(timeout),
                httpx.AsyncClient(transport=self._transport, timeout=timeout) as http,
            ):
                r = await http.post(self.url, json=body, headers={"Authorization": f"Bearer {key}"})
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LlmError("连不上模型服务", billable=False) from e
        except (TimeoutError, httpx.HTTPError) as e:
            raise LlmError("模型服务超时或中断", billable=True) from e
        if r.status_code != 200:
            log.warning("rules_llm status=%s", r.status_code)
            busy = r.status_code in BUSY_STATUS
            raise LlmError(f"模型服务返回 {r.status_code}", billable=False, busy=busy)
        try:
            data = r.json()
            usage = data["usage"]
            cached = int(usage.get("prompt_cache_hit_tokens") or 0)
            return LlmReply(
                text=data["choices"][0]["message"]["content"] or "",
                tokens_in=max(0, int(usage["prompt_tokens"]) - cached),
                tokens_cached=cached,
                tokens_out=int(usage["completion_tokens"]),
            )
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LlmError("模型服务返回的格式不对", billable=True) from e


mock = MockLlm()


def rules_llm() -> RulesLlm:
    return DeepSeekLlm() if get_settings().rules_llm_provider == "deepseek" else mock
