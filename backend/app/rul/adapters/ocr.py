"""扫描页的文字识别（S24c，硬性规则 6）。

- mock（默认）：不联网，返回 mock.texts 里排好的文字。
- deepseek：官方 OCR 接口，按页计费，识别失败不计费；和模型共用密钥、共用 RULES_LLM_PROVIDER。

只发扫描页的图片；日志只记状态码。
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 200  # 对方最长 180 秒
BATCH = 10

_BOX = re.compile(r"<[|｜]box[|｜]>.*?<[|｜]/box[|｜]>", re.S)
_TOKEN = re.compile(r"<[|｜]/?[a-z_]+[|｜]>")


@dataclass(frozen=True)
class OcrPage:
    text: str
    cut: bool  # 太长被截断


class OcrError(Exception):
    """billable=True：对方可能已经识别并计费（超时、断线）。"""

    def __init__(self, reason: str, *, billable: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.billable = billable


class Ocr(Protocol):
    async def read(self, pdf: bytes, pages: int) -> list[OcrPage]: ...


def clean(text: str) -> str:
    """去掉坐标和标记，只留文字。"""
    text = _TOKEN.sub("", _BOX.sub("", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@dataclass
class MockOcr:
    texts: list[Any] = field(default_factory=list)  # 按页取；异常则抛出
    calls: list[int] = field(default_factory=list)  # 每次的页数

    def reset(self) -> None:
        self.texts, self.calls = [], []

    async def read(self, pdf: bytes, pages: int) -> list[OcrPage]:
        assert pdf.startswith(b"%PDF")
        self.calls.append(pages)
        out = []
        for _ in range(pages):
            x = self.texts.pop(0) if self.texts else ""
            if isinstance(x, Exception):
                raise x
            out.append(OcrPage(x, False))
        return out


class DeepSeekOcr:
    url = "https://api.deepseek.com/v1/tools/ocr"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def read(self, pdf: bytes, pages: int) -> list[OcrPage]:
        key = get_settings().deepseek_api_key
        if not key:
            raise OcrError("NO_KEY")
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=TIMEOUT_SECONDS
            ) as http:
                r = await http.post(
                    self.url,
                    data={"purpose": "text_recognition"},
                    files={"file": ("pages.pdf", pdf, "application/pdf")},
                    headers={"Authorization": f"Bearer {key}"},
                )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise OcrError("UNREACHABLE") from e
        except httpx.HTTPError as e:
            raise OcrError("TIMEOUT", billable=True) from e
        if r.status_code != 200:
            log.warning("rules_ocr status=%s", r.status_code)
            raise OcrError("SERVICE")
        try:
            data = r.json()
            if "error" in data:  # 识别开始后才失败的，状态码也是 200；不计费
                log.warning("rules_ocr failed")
                raise OcrError("SERVICE")
            rows = sorted(data["pages"], key=lambda p: p["index"])
            out = [OcrPage(clean(p["text"]), p["finish_reason"] == "length") for p in rows]
        except (ValueError, KeyError, TypeError) as e:
            raise OcrError("FORMAT", billable=True) from e
        if len(out) != pages:
            raise OcrError("FORMAT", billable=True)
        return out


mock = MockOcr()


def ocr() -> Ocr:
    return DeepSeekOcr() if get_settings().rules_llm_provider == "deepseek" else mock
