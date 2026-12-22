"""网页搜索和网页读取（S27f，ADR 0014，硬性规则 6）。

- mock（默认）：不联网，返回固定的示例网页。
- deepseek：官方 Search / Fetch 接口，和模型共用密钥。网页由服务商去读，本机不连陌生网站。

只发出搜索词和网址；日志只记状态码。不自动重试。
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Hit:
    title: str
    url: str
    site: str
    date: str | None
    summary: str


@dataclass(frozen=True)
class Page:
    title: str
    content: str  # Markdown


class WebError(Exception):
    """billable=True：可能已经计费（超时）。"""

    def __init__(self, reason: str, *, billable: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.billable = billable


class Web(Protocol):
    async def search(self, query: str, count: int) -> list[Hit]:
        """没有结果时返回空列表（不计费）。"""
        ...

    async def fetch(self, url: str) -> Page | None:
        """取不到内容时返回 None（不计费）。"""
        ...


MOCK_SITE = "https://publisher.example.com"
MOCK_PDF_URL = f"{MOCK_SITE}/catan/rulebook-zh.pdf"
MOCK_FAQ_URL = f"{MOCK_SITE}/catan/faq"
MOCK_LICENSE = "规则书可供个人和门店免费下载使用"


def _hits() -> list[Hit]:
    return [
        Hit("卡坦岛 规则书（中文）", f"{MOCK_PDF_URL}#1", "示例出版社", "2025-03-01", "官方规则书"),
        Hit("卡坦岛 常见问题", MOCK_FAQ_URL, "示例出版社", None, "官方 FAQ"),
        Hit("卡坦岛规则讨论", "https://boardgamegeek.com/thread/1", "BGG", None, "玩家讨论"),
        Hit("卡坦岛规则整理", "https://fans.example.org/catan", "玩家博客", None, "玩家整理"),
    ]


@dataclass
class MockWeb:
    hits: list[Hit] | Exception = field(default_factory=_hits)
    pages: dict[str, Page] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)

    def reset(self) -> None:
        self.hits, self.calls = _hits(), []
        text = f"# 常见问题\n{MOCK_LICENSE}。\n[规则书]({MOCK_PDF_URL}) [勘误](/catan/errata.pdf)"
        self.pages = {MOCK_FAQ_URL: Page("卡坦岛 常见问题", text)}

    async def search(self, query: str, count: int) -> list[Hit]:
        self.calls.append(("search", query))
        if isinstance(self.hits, Exception):
            raise self.hits
        return self.hits[:count]

    async def fetch(self, url: str) -> Page | None:
        self.calls.append(("fetch", url))
        return self.pages.get(url)


mock = MockWeb()
mock.reset()


class DeepSeekWeb:
    base = "https://api.deepseek.com/v1/tools"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        key = get_settings().deepseek_api_key
        if not key:
            raise WebError("NO_KEY")
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=TIMEOUT_SECONDS
            ) as http:
                r = await http.post(
                    f"{self.base}/{path}", json=body, headers={"Authorization": f"Bearer {key}"}
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise WebError("UNREACHABLE") from e
        except httpx.HTTPError as e:
            raise WebError("TIMEOUT", billable=True) from e
        if path == "fetch" and r.status_code in (400, 403, 404):
            return None  # 网站拒绝、网址不可用或没有正文
        if r.status_code != 200:
            log.warning("agent_web path=%s status=%s", path, r.status_code)
            raise WebError("SERVICE")
        try:
            data = r.json()
        except ValueError as e:
            raise WebError("FORMAT", billable=True) from e
        if not isinstance(data, dict):
            raise WebError("FORMAT", billable=True)
        return data

    async def search(self, query: str, count: int) -> list[Hit]:
        data = await self._post("search", {"query": query, "count": count})
        return [
            Hit(
                title=str(x.get("title") or ""),
                url=str(x.get("url") or ""),
                site=str(x.get("site_name") or ""),
                date=str(x["date"])[:10] if x.get("date") else None,
                summary=str(x.get("summary") or x.get("snippet") or ""),
            )
            for x in (data or {}).get("results") or []
        ]

    async def fetch(self, url: str) -> Page | None:
        data = await self._post("fetch", {"url": url})
        if data is None or not data.get("content"):
            return None
        return Page(str(data.get("title") or ""), str(data["content"]))


def web() -> Web:
    return mock if get_settings().agent_web_provider == "mock" else DeepSeekWeb()
