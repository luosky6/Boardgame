"""扫描页的文字识别（S24c，硬性规则 6）。

- mock（默认）：不联网，返回 mock.texts 里排好的文字。
- deepseek：官方 OCR 接口，按页计费，识别失败不计费；和模型共用密钥、共用 RULES_LLM_PROVIDER。

只发扫描页的图片；日志只记状态码。

整页识别时，接口会把图表当成插图跳过；表格读出来也常错行。所以用版面识别模式，
把插图和表格的位置一起取回，交给店长核对。
"""

import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 200  # 对方最长 180 秒
BATCH = 10

PICTURES = {"image", "figure", "chart"}
MIN_AREA = 20_000  # 插图至少占整页 2% 才算（坐标是千分比）；更小的多是图标（占位）

_BLOCK = re.compile(
    r"<[|｜]ref[|｜]>([a-z_]+)<[|｜]/ref[|｜]>\s*<[|｜]box[|｜]>\s*"
    r"\[\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]\]\s*<[|｜]/box[|｜]>"
    r"(.*?)(?=<[|｜]ref[|｜]>|\Z)",
    re.S,
)
_TABLE = re.compile(r"<table.*?(?:</table>|\Z)", re.S | re.I)
_BOX = re.compile(r"<[|｜]box[|｜]>.*?<[|｜]/box[|｜]>", re.S)
_TOKEN = re.compile(r"<[|｜]/?[a-z_]+[|｜]>")


@dataclass(frozen=True)
class OcrPage:
    text: str
    cut: bool  # 太长被截断
    # 要店长核对的插图和表格：{"table": 是否表格, "box": 千分比坐标, "text": 读出的文字}
    regions: list[dict[str, Any]] = field(default_factory=list)


class OcrError(Exception):
    """billable=True：对方可能已经识别并计费（超时、断线）。"""

    def __init__(self, reason: str, *, billable: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.billable = billable


class Ocr(Protocol):
    async def read(self, pdf: bytes, pages: int) -> list[OcrPage]: ...


class _Rows(HTMLParser):
    """表格转成一行一行的文字，跨行跨列的格子重复写出，免得列对不上。"""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.held: dict[int, tuple[int, str]] = {}  # 列号 → 还要占几行、内容
        self.cell: list[str] | None = None
        self.span = (1, 1)

    def _fill(self) -> None:
        row = self.rows[-1]
        while (got := self.held.get(len(row))) is not None:
            left, text = got
            if left > 1:
                self.held[len(row)] = (left - 1, text)
            else:
                del self.held[len(row)]
            row.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            if not self.rows:
                self.rows.append([])
            self._fill()
            got = dict(attrs)

            def size(k: str) -> int:
                v = got.get(k) or ""
                return min(max(int(v), 1), 50) if v.isdecimal() else 1

            self.span, self.cell = (size("rowspan"), size("colspan")), []

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self.cell is not None:
            text, (down, across) = " ".join("".join(self.cell).split()), self.span
            for _ in range(across):
                if down > 1:
                    self.held[len(self.rows[-1])] = (down - 1, text)
                self.rows[-1].append(text)
            self.cell = None
        elif tag == "tr" and self.rows:
            self._fill()


def _table(m: re.Match[str]) -> str:
    p = _Rows()
    p.feed(m[0])
    p.close()
    return "\n" + "\n".join(" | ".join(r) for r in p.rows if any(r)) + "\n"


def clean(text: str) -> str:
    """去掉版面标签、坐标和标记，只留文字；表格改成竖线分隔的行。"""
    text = _BLOCK.sub(lambda m: m[6].strip() + "\n\n" if m[6].strip() else "", text)
    text = _TABLE.sub(_table, _TOKEN.sub("", _BOX.sub("", text)))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def regions(text: str) -> list[dict[str, Any]]:
    """整页里没读出来的插图，和读出来但可能错行的表格。"""
    out = []
    for m in _BLOCK.finditer(text):
        x1, y1, x2, y2 = (min(int(v), 1000) for v in m.groups()[1:5])
        table = m[1] == "table" or "<table" in m[6].lower()
        big = (x2 - x1) * (y2 - y1) >= MIN_AREA
        if x2 > x1 and y2 > y1 and (table or (m[1] in PICTURES and big)):
            out.append({"table": table, "box": [x1, y1, x2, y2], "text": clean(m[6])})
    return out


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
            out.append(x if isinstance(x, OcrPage) else OcrPage(x, False))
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
                    data={"purpose": "rich_layout_recognition"},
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
            out = [
                OcrPage(clean(p["text"]), p["finish_reason"] == "length", regions(p["text"]))
                for p in rows
            ]
        except (ValueError, KeyError, TypeError) as e:
            raise OcrError("FORMAT", billable=True) from e
        if len(out) != pages:
            raise OcrError("FORMAT", billable=True)
        return out


mock = MockOcr()


def ocr() -> Ocr:
    return DeepSeekOcr() if get_settings().rules_llm_provider == "deepseek" else mock
