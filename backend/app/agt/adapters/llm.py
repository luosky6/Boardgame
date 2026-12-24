"""门店助手的模型适配器（ADR 0014，硬性规则 6）。

内部消息按 Anthropic Messages 的方式组织：每条消息由文字、工具调用、工具结果三种内容块组成；
各家接口的格式差异只在这里转换。

- mock（默认）：不联网，测试里用 `mock.script` 排好每一步返回什么。
- deepseek：OpenAI 兼容接口的函数调用，关闭思考。密钥只放环境变量 DEEPSEEK_API_KEY。

适配器自己不重试；`LlmError.retry` 说明能不能由循环重试（S30）。
日志只记状态和用量，不记提问、回答和工具内容。
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal, Protocol

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
MAX_OUTPUT_TOKENS = 1000
WB_OUTPUT_TOKENS = 5000  # 工作台：回答带表格（S27d）；采购录入一次列 40 行（S27e）
STREAM_SECONDS = 120  # 流式输出整段的上限；两段数据之间仍按 TIMEOUT_SECONDS

BUSY_STATUS = (429, 503)  # 服务商没有受理，可以重试

OnText = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class Text:
    text: str
    type: Literal["text"] = "text"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    type: Literal["tool_call"] = "tool_call"


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str  # JSON 文本，已去掉个人信息
    is_error: bool = False
    type: Literal["tool_result"] = "tool_result"


Block = Text | ToolCall | ToolResult


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class StepReply:
    blocks: tuple[Text | ToolCall, ...]
    tokens_in: int  # 不含命中缓存的
    tokens_cached: int
    tokens_out: int
    # STOP 正常结束；LENGTH 达到长度上限，内容不完整；BLOCKED 被服务商拦截或中断（S30）
    finish: Literal["STOP", "LENGTH", "BLOCKED"] = "STOP"

    @property
    def calls(self) -> list[ToolCall]:
        return [b for b in self.blocks if isinstance(b, ToolCall)]

    @property
    def text(self) -> str:
        return "".join(b.text for b in self.blocks if isinstance(b, Text)).strip()


class LlmError(Exception):
    """billable=True：对方可能已经计费（超时、返回内容不完整），按预留的最大值计入。
    retry=True：对方明确没有受理（连不上、限流），可以重试。"""

    def __init__(self, reason: str, *, billable: bool, retry: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.billable = billable
        self.retry = retry


class AgentLlm(Protocol):
    name: str

    async def step(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        on_text: OnText | None = None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> StepReply:
        """on_text 不为空时流式输出：回答的文字一段一段交给它（S27d）。"""
        ...


# ---------- 模拟 ----------

Scripted = str | ToolCall | list[ToolCall] | StepReply | Exception | Callable[..., Any]


@dataclass
class MockAgentLlm:
    """script 里每一项对应一步：字符串 = 作答；ToolCall / 列表 = 调用工具；异常 = 出错；
    函数 = 用 (system, messages, tools) 现算。

    没有排脚本时（dev、test 服务器）：第一步按关键词调用提供的工具，第二步作答，
    便于不联网也能看到卡片；关键词都没命中就直接作答"好的"。"""

    name: str = "mock"
    script: list[Scripted] = field(default_factory=list)
    calls: list[tuple[str, list[Message], list[ToolSpec]]] = field(default_factory=list)
    on_call: Callable[[], Any] | None = None

    def reset(self) -> None:
        self.script, self.calls, self.on_call = [], [], None

    async def step(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        on_text: OnText | None = None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> StepReply:
        self.calls.append((system, list(messages), list(tools)))
        if self.on_call is not None:
            await self.on_call()
        item: Any = self.script.pop(0) if self.script else _guess(messages, tools)
        if callable(item) and not isinstance(item, ToolCall):
            item = item(system, messages, tools)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, StepReply):
            return item
        if isinstance(item, ToolCall):
            item = [item]
        blocks: tuple[Text | ToolCall, ...] = (
            tuple(item) if isinstance(item, list) else (Text(str(item)),)
        )
        if on_text is not None:
            for b in blocks:
                if isinstance(b, Text):
                    third = max(1, len(b.text) // 3)
                    for i in range(0, len(b.text), third):
                        await on_text(b.text[i : i + third])
                        await asyncio.sleep(0)
        return StepReply(blocks, tokens_in=1000, tokens_cached=0, tokens_out=100)


_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("free_tables", ("空桌", "有位", "座位")),
    ("opening_hours", ("几点", "营业", "关门", "开门")),
    ("prices", ("多少钱", "价格", "收费", "怎么算钱")),
    ("pick_games", ("推荐", "玩什么", "选桌游")),
    ("my_play", ("计时", "玩了多久", "消费")),
    ("my_reservations", ("预约", "拼团")),
    ("my_points", ("积分",)),
    ("table_board", ("桌况",)),
    ("open_tickets", ("工单",)),
    ("to_reshelve", ("归位",)),
    # S27b：dev / test 服务器上也能看到待确认卡片
    ("propose_call_staff", ("叫店员", "叫个店员", "叫一下店员")),
    # S27c
    ("analyze_overview", ("生意", "营业额", "经营")),
    ("analyze_purchase", ("补货", "采购")),
)


def _last_month() -> str:
    from app.core import clock  # noqa: PLC0415

    first = clock.now().astimezone(clock.DISPLAY_TZ).date().replace(day=1)
    prev = first - timedelta(days=1)
    return f"{prev:%Y-%m}"


# S27d 工作台：带固定参数的示例，dev / test 服务器上也能看到改设置卡片、页面入口、后台任务
_KEYWORD_ARGS: tuple[tuple[str, tuple[str, ...], Callable[[], dict[str, Any]]], ...] = (
    ("propose_config", ("推荐数",), lambda: {"target": "rul.basic", "changes": {"pick_count": 5}}),
    ("open_page", ("退款",), lambda: {"page": "FINANCE", "why": "退款"}),
    # S27e
    (
        "propose_purchase",
        ("入库",),
        lambda: {
            "items": [
                {"name": "卡坦岛", "count": 2, "unit_price": "168"},
                {"name": "示例新游", "count": 1, "unit_price": "99.5", "gstone_link": "12345"},
                {"name": "没有链接的新游", "count": 1},
            ],
            "channel": "网店",
            "total": "450",
        },
    ),
    # S27f：同一步里先搜再出卡片（工具按顺序执行），网址和模拟网页一致
    ("search_rules", ("规则书",), lambda: {"query": "卡坦岛 规则书 官方 PDF"}),
    (
        "read_rule_page",
        ("规则书",),
        lambda: {"url": "https://publisher.example.com/catan/faq"},
    ),
    (
        "propose_rule_sources",
        ("规则书",),
        lambda: {
            "name": "卡坦岛",
            "sources": [
                {
                    "url": "https://publisher.example.com/catan/rulebook-zh.pdf",
                    "kind": "RULEBOOK",
                    "name": "卡坦岛 规则书",
                    "publisher": "示例出版社",
                    "language": "简体中文",
                    "version": "2025-03",
                    "license": "规则书可供个人和门店免费下载使用",
                    "basis": "出版社官网的下载链接",
                },
                {
                    "url": "https://publisher.example.com/catan/faq",
                    "kind": "FAQ",
                    "name": "卡坦岛 常见问题",
                    "publisher": "示例出版社",
                    "language": "简体中文",
                    "basis": "出版社官网的常见问题页",
                },
            ],
        },
    ),
    ("propose_rule_kb", ("建库",), lambda: {"name": "卡坦岛"}),
    ("start_job", ("小结",), lambda: {"kind": "MONTH_SUMMARY", "month": _last_month()}),
)


def _guess(messages: list[Message], tools: list[ToolSpec]) -> Any:
    if any(isinstance(b, ToolResult) for b in messages[-1].blocks):
        return "以上是查询结果（模拟模型）。"
    text = "".join(b.text for b in messages[-1].blocks if isinstance(b, Text))
    offered = {t.name for t in tools}
    calls = [
        ToolCall(f"mock{i}", name, {})
        for i, (name, words) in enumerate(_KEYWORDS)
        if name in offered and any(w in text for w in words)
    ]
    calls += [
        ToolCall(f"mockw{i}", name, args())
        for i, (name, words, args) in enumerate(_KEYWORD_ARGS)
        if name in offered and any(w in text for w in words)
    ]
    return calls or "好的"


# ---------- DeepSeek（OpenAI 兼容的函数调用）----------


def to_openai(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for m in messages:
        texts = [b.text for b in m.blocks if isinstance(b, Text)]
        calls = [b for b in m.blocks if isinstance(b, ToolCall)]
        results = [b for b in m.blocks if isinstance(b, ToolResult)]
        if m.role == "assistant":
            row: dict[str, Any] = {"role": "assistant", "content": "\n".join(texts) or None}
            if calls:
                row["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.name,
                            "arguments": json.dumps(c.args, ensure_ascii=False),
                        },
                    }
                    for c in calls
                ]
            out.append(row)
            continue
        out += [{"role": "tool", "tool_call_id": r.call_id, "content": r.content} for r in results]
        if texts:
            out.append({"role": "user", "content": "\n".join(texts)})
    return out


def tools_openai(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.schema},
        }
        for t in tools
    ]


_FINISH: dict[Any, Literal["STOP", "LENGTH", "BLOCKED"]] = {
    "length": "LENGTH",
    "content_filter": "BLOCKED",
    "insufficient_system_resource": "BLOCKED",
}


def from_openai(data: dict[str, Any]) -> StepReply:
    choice = data["choices"][0]
    msg = choice["message"]
    blocks: list[Text | ToolCall] = []
    if msg.get("content"):
        blocks.append(Text(msg["content"]))
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"]["arguments"] or "{}")
        except ValueError:
            args = {"__invalid__": True}
        if not isinstance(args, dict):
            args = {"__invalid__": True}
        blocks.append(ToolCall(c["id"], c["function"]["name"], args))
    usage = data["usage"]
    cached = int(usage.get("prompt_cache_hit_tokens") or 0)
    return StepReply(
        tuple(blocks),
        tokens_in=max(0, int(usage["prompt_tokens"]) - cached),
        tokens_cached=cached,
        tokens_out=int(usage["completion_tokens"]),
        finish=_FINISH.get(choice.get("finish_reason"), "STOP"),
    )


def _refused(status: int) -> LlmError:
    return LlmError(f"模型服务返回 {status}", billable=False, retry=status in BUSY_STATUS)


class DeepSeekAgentLlm:
    name = "deepseek-flash"
    url = "https://api.deepseek.com/chat/completions"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def step(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        on_text: OnText | None = None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> StepReply:
        key = get_settings().deepseek_api_key
        if not key:
            raise LlmError("没有配置 DEEPSEEK_API_KEY", billable=False)
        body: dict[str, Any] = {
            "model": self.name,
            "messages": to_openai(system, messages),
            "thinking": {"type": "disabled"},
            "max_tokens": max_tokens,
            "temperature": 0,
        }
        if tools:
            body["tools"] = tools_openai(tools)
        if on_text is not None:
            return await self._stream(body, key, on_text)
        try:
            async with (
                asyncio.timeout(TIMEOUT_SECONDS),
                httpx.AsyncClient(transport=self._transport, timeout=TIMEOUT_SECONDS) as http,
            ):
                r = await http.post(self.url, json=body, headers={"Authorization": f"Bearer {key}"})
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LlmError("连不上模型服务", billable=False, retry=True) from e
        except (TimeoutError, httpx.HTTPError) as e:
            raise LlmError("模型服务超时或中断", billable=True) from e
        if r.status_code != 200:
            log.warning("agent_llm status=%s", r.status_code)
            raise _refused(r.status_code)
        try:
            return from_openai(r.json())
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LlmError("模型服务返回的格式不对", billable=True) from e

    async def _stream(self, body: dict[str, Any], key: str, on_text: OnText) -> StepReply:
        """流式输出（S27d）：文字片段边到边交出去；工具调用的片段按序号拼起来。"""
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
        texts: list[str] = []
        calls: dict[int, dict[str, str]] = {}
        usage: dict[str, Any] | None = None
        finish: str | None = None
        try:
            async with (
                asyncio.timeout(STREAM_SECONDS),
                httpx.AsyncClient(transport=self._transport, timeout=TIMEOUT_SECONDS) as http,
                http.stream(
                    "POST", self.url, json=body, headers={"Authorization": f"Bearer {key}"}
                ) as r,
            ):
                if r.status_code != 200:
                    log.warning("agent_llm status=%s", r.status_code)
                    raise _refused(r.status_code)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    chunk = json.loads(raw)
                    usage = chunk.get("usage") or usage
                    for choice in chunk.get("choices") or []:
                        finish = choice.get("finish_reason") or finish
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            texts.append(delta["content"])
                            await on_text(delta["content"])
                        for c in delta.get("tool_calls") or []:
                            got = calls.setdefault(
                                int(c.get("index", 0)), {"id": "", "name": "", "args": ""}
                            )
                            got["id"] = c.get("id") or got["id"]
                            fn = c.get("function") or {}
                            got["name"] += fn.get("name") or ""
                            got["args"] += fn.get("arguments") or ""
        except LlmError:
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LlmError("连不上模型服务", billable=False, retry=True) from e
        except (TimeoutError, httpx.HTTPError, ValueError) as e:
            raise LlmError("模型服务超时或中断", billable=True) from e
        if usage is None:
            raise LlmError("模型服务没有返回用量", billable=True)
        message: dict[str, Any] = {
            "content": "".join(texts),
            "tool_calls": [
                {"id": c["id"], "function": {"name": c["name"], "arguments": c["args"]}}
                for _, c in sorted(calls.items())
            ],
        }
        try:
            choice = {"message": message, "finish_reason": finish}
            return from_openai({"choices": [choice], "usage": usage})
        except (ValueError, KeyError, TypeError) as e:
            raise LlmError("模型服务返回的格式不对", billable=True) from e


mock = MockAgentLlm()


def agent_llm() -> AgentLlm:
    return DeepSeekAgentLlm() if get_settings().agent_llm_provider == "deepseek" else mock
