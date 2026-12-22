"""S27f 找规则（验收用例 S27f-AC-01~12）。只用模拟模型、模拟网页和模拟下载，不联网。"""

import asyncio
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from app.agt.adapters import web
from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.agt.models import AgtTurn
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.rul.adapters import download
from app.rul.models import RuleSource
from app.rul.service import sources
from tests.agt.test_purchase import add
from tests.agt.test_workbench import ask, card_entries, entries, new_session
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import setup

URL = "/api/v1/rul/sources"
PDF, FAQ = web.MOCK_PDF_URL, web.MOCK_FAQ_URL


@pytest.fixture(autouse=True)
async def _world(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "agt_file_dir", str(tmp_path))
    agent.reset()
    web.mock.reset()
    await setup()
    yield
    agent.reset()
    web.mock.reset()


def item(url: str = PDF, **kw: Any) -> dict[str, Any]:
    return {
        "url": url,
        "kind": "RULEBOOK",
        "name": "卡坦岛 规则书",
        "publisher": "示例出版社",
        "language": "简体中文",
        "basis": "出版社官网",
        **kw,
    }


def propose(*items: dict[str, Any], name: str = "卡坦岛") -> ToolCall:
    return ToolCall("p", "propose_rule_sources", {"name": name, "sources": list(items)})


SEARCH = ToolCall("s", "search_rules", {"query": "卡坦岛 规则书"})


async def steps(sid: str) -> list[dict[str, Any]]:
    return [e["data"] for e in await entries(sid) if e["kind"] == "STEP"]


async def run(*script: Any, text: str = "帮我找卡坦岛的规则") -> str:
    sid = await new_session()
    agent.script = [*script, "好了"]
    await ask(sid, text)
    return sid


async def post(body: dict[str, Any], by: Any = MANAGER) -> httpx.Response:
    async with client(by) as c:
        return await c.post(URL, json=body, headers={"Idempotency-Key": uuid.uuid4().hex})


async def count() -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(RuleSource)) or 0


def body(title: uuid.UUID, **kw: Any) -> dict[str, Any]:
    return {**item(), "title_id": str(title), "license": "可免费下载", "download": True, **kw}


def files() -> list[Path]:
    return [p for p in Path(get_settings().agt_file_dir).rglob("*") if p.is_file()]


# ---------- 查找和出卡片 ----------


async def test_find_and_propose():
    """AC-01：搜、读、出卡片；含等级和依据；第三方不列；确认前什么都不保存。"""
    tid, _ = await add("卡坦岛")
    sid = await run(
        SEARCH,
        ToolCall("r", "read_rule_page", {"url": FAQ}),
        propose(
            item(license=web.MOCK_LICENSE),
            item(FAQ, kind="FAQ", license="网页上没有的授权说明"),
            item("https://publisher.example.com/catan/errata.pdf", kind="ERRATA"),
        ),
    )
    [c] = await card_entries(sid)
    d = c["display"]
    assert c["action"] == "RULE_SOURCES"
    assert d["titles"][d["pick"]]["id"] == str(tid)
    a, b, e = d["sources"]
    assert (a["level"], a["site"], a["download"]) == ("A", "publisher.example.com", True)
    assert a["license"] == web.MOCK_LICENSE
    assert b["license"] is None and b["download"] is False  # 网页里找不到原话，不采用
    assert e["url"].endswith("errata.pdf")  # 网页里的相对链接也认得
    assert "boardgamegeek" not in (await steps(sid))[0]["shown"]
    assert await count() == 0 and files() == []


async def test_only_seen_urls():
    """AC-02、03：没出现过的网址不读、不进卡片；全去掉时不出卡片。"""
    await add("卡坦岛")
    evil = "https://evil.example.com/x?secret=1"
    sid = await run(
        SEARCH,
        ToolCall("r", "read_rule_page", {"url": evil}),
        ToolCall("r2", "read_rule_page", {"url": "https://boardgamegeek.com/thread/1"}),
        propose(item(evil), item("https://www.scribd.com/doc/1")),
        propose(item(), item(evil)),
    )
    got = await steps(sid)
    assert [x["error"] for x in got] == [
        None,
        "URL_NOT_ALLOWED",
        "URL_NOT_ALLOWED",
        "NO_SOURCE",
        None,
    ]
    assert [k for k, _ in web.mock.calls] == ["search"]
    [c] = await card_entries(sid)
    assert [x["url"] for x in c["display"]["sources"]] == [PDF]


async def test_urls_from_manager_and_earlier_turns():
    """店长发来的网址、上一轮搜到的网址都可以用。"""
    await add("卡坦岛")
    mine = "https://other.example.com/rules"
    web.mock.pages[mine] = web.Page("规则", "正文")
    sid = await run(
        ToolCall("r", "read_rule_page", {"url": mine}), SEARCH, text=f"看看 {mine}，再找卡坦岛"
    )
    assert [x["error"] for x in await steps(sid)] == [None, None]
    agent.script = [propose(item()), "好了"]
    await ask(sid, "把规则书存下来")
    assert len(await card_entries(sid)) == 1


async def test_title_must_exist_and_similar_not_picked():
    await add("卡坦岛：海洋扩展版")
    saved = ToolCall("l", "list_rule_sources", {"name": "不存在的桌游"})
    sid = await run(saved, SEARCH, propose(item(), name="不存在的桌游"), propose(item()))
    assert [x["error"] for x in await steps(sid)] == ["NOT_FOUND", None, "NOT_FOUND", None]
    [c] = await card_entries(sid)
    assert c["display"]["pick"] is None


async def test_dead_links_and_pdf(monkeypatch):
    """出卡片前先探链接：失效的不列；PDF 不送去读，不花钱。"""
    await add("卡坦岛")

    async def gone(urls: list[str]) -> set[str]:
        return {PDF}

    monkeypatch.setattr("app.rul.service.gone_links", gone)
    sid = await run(
        SEARCH,
        ToolCall("r", "read_rule_page", {"url": PDF}),
        propose(item(), item(FAQ, kind="FAQ")),
    )
    assert [x["error"] for x in await steps(sid)] == [None, "PDF", None]
    assert "失效" in (await steps(sid))[2]["shown"]
    [c] = await card_entries(sid)
    assert [x["url"] for x in c["display"]["sources"]] == [FAQ]
    assert len(web.mock.calls) == 1


async def test_nothing_official():
    """搜不到官方来源：说没有，不凑数，也不计费。"""
    web.mock.hits = []
    sid = await run(SEARCH)
    assert (await steps(sid))[0]["error"] == "NOT_FOUND"


async def test_cost_and_limit():
    """AC-11：每次查找计入这一轮的费用；到 12 次后不再查；服务出错不计费。"""
    sid = await run(*[SEARCH] * 14)
    assert len(web.mock.calls) == 12
    assert [x["error"] for x in await steps(sid)][-2:] == ["TOO_MANY", "TOO_MANY"]
    async with UnitOfWork() as s:
        cost = (await s.scalars(select(AgtTurn.cost_micro))).one()
    agent.script = []
    model_only = 15 * (1000 * 2000 + 100 * 8000) // 1000
    assert cost == model_only + 12 * 5000

    web.mock.hits = web.WebError("SERVICE")
    sid = await run(SEARCH)
    assert (await steps(sid))[0]["error"] == "SERVICE"
    async with UnitOfWork() as s:
        last = await s.scalar(select(AgtTurn.cost_micro).order_by(AgtTurn.id.desc()).limit(1))
    assert last == 2 * 2800


async def test_deepseek_adapter(monkeypatch):
    """请求格式、空结果、读不到、服务错误。"""
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "k")

    def handler(r: httpx.Request) -> httpx.Response:
        assert r.headers["authorization"] == "Bearer k"
        if r.url.path.endswith("/search"):
            row = {"title": "t", "url": PDF, "summary": "s", "site_name": None, "date": None}
            return httpx.Response(200, json={"results": [row]})
        if b"gone" in r.content:
            return httpx.Response(404, json={})
        return httpx.Response(500, json={})

    w = web.DeepSeekWeb(httpx.MockTransport(handler))
    assert await w.search("q", 3) == [web.Hit("t", PDF, "", None, "s")]
    assert await w.fetch("https://gone.example.com/") is None
    with pytest.raises(web.WebError) as e:
        await w.fetch("https://a.example.com/")
    assert e.value.billable is False


# ---------- 保存 ----------


async def test_save_pdf_download_delete():
    """AC-05、12：保存文件、登记、审计、下载、删除。"""
    tid, _ = await add("卡坦岛")
    r = await post(body(tid, url=PDF + "#1"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["level"], out["url"], out["title"]) == ("A", PDF, "卡坦岛")
    assert out["size"] == len(download.MOCK_PDF) and len(files()) == 1
    async with client(MANAGER) as c:
        f = await c.get(f"{URL}/{out['id']}/file")
        assert f.content == download.MOCK_PDF
        assert f.headers["content-disposition"].startswith("attachment")
        assert len((await c.get(URL)).json()) == 1
        assert (await c.delete(f"{URL}/{out['id']}")).status_code == 204
        assert (await c.get(f"{URL}/{out['id']}/file")).status_code == 404
    assert await count() == 0 and files() == []
    async with UnitOfWork() as s:
        q = select(AuditLog.action).where(AuditLog.action.like("rul.source.%"))
        assert set(await s.scalars(q)) == {"rul.source.save", "rul.source.delete"}


async def test_save_link_only():
    """AC-06：只登记链接时不下载；官方回复是 B 级。"""
    tid, _ = await add("卡坦岛")
    r = await post(body(tid, url=FAQ, kind="REPLY", download=False))
    assert r.json()["size"] is None and r.json()["level"] == "B"
    assert files() == []


async def test_save_refused():
    """AC-04、10：授权说明为空、不允许的网站和地址、没有权限、作品不存在。"""
    tid, _ = await add("卡坦岛")
    assert (await post(body(tid, license="  "))).status_code == 422
    for bad in (
        "https://boardgamegeek.com/x.pdf",
        "http://127.0.0.1/x.pdf",
        "http://localhost/x.pdf",
        "https://u:p@a.example.com/x.pdf",
        "https://a.example.com:8443/x.pdf",
        "ftp://a.example.com/x.pdf",
    ):
        r = await post(body(tid, url=bad))
        assert (r.status_code, r.json()["code"]) == (422, "RUL_SOURCE_URL"), bad
    assert (await post(body(tid), by=CLERK)).status_code == 403
    assert (await post(body(uuid.uuid4()))).status_code == 404
    async with client(CLERK) as c:
        assert (await c.get(URL)).status_code == 403
    assert await count() == 0 and files() == []


async def test_same_url_once():
    """AC-09：再保存一次、或同时到达，只有一份记录和一个文件。"""
    tid, _ = await add("卡坦岛")
    rs = await asyncio.gather(*(post(body(tid)) for _ in range(4)))
    assert {r.status_code for r in rs} == {200}
    assert len({r.json()["id"] for r in rs}) == 1
    assert (await post(body(tid))).json()["id"] == rs[0].json()["id"]
    assert await count() == 1 and len(files()) == 1


async def test_failed_download_saves_nothing(monkeypatch):
    tid, _ = await add("卡坦岛")

    async def fail(url: str, path: Path) -> download.Saved:
        raise download.DownloadError("NOT_PDF")

    monkeypatch.setattr(sources.download, "fetch_rulebook", fail)
    r = await post(body(tid))
    assert (r.status_code, r.json()["code"]) == (422, "RUL_SOURCE_NOT_PDF")
    assert await count() == 0


# ---------- 下载防护（AC-07、08）----------

DNS = {
    "ok.example.com": ["93.184.216.34"],
    "inner.example.com": ["10.0.0.5"],
    "mixed.example.com": ["93.184.216.34", "127.0.0.1"],
    "meta.example.com": ["169.254.169.254"],
    "v6.example.com": ["::1"],
    "mapped.example.com": ["::ffff:10.0.0.5"],
    "nat64.example.com": ["64:ff9b::a00:5"],
    "fake.example.com": ["198.18.0.9"],
}


async def resolve(host: str, port: int) -> list[str]:
    return DNS[host]


async def fetch(url: str, path: Path, handler: Any) -> tuple[Any, list[str]]:
    """返回（结果或失败原因，实际连过的地址）。"""
    hit: list[str] = []

    def record(r: httpx.Request) -> httpx.Response:
        hit.append(r.url.host)
        assert r.headers["host"] == r.extensions["sni_hostname"]
        return handler(r)

    try:
        got: Any = await download.download_pdf(
            url, path, resolve=resolve, transport=httpx.MockTransport(record)
        )
    except download.DownloadError as e:
        got = e.reason
        assert not path.exists()
    return got, hit


def reply(content: bytes, **headers: str) -> httpx.Response:
    """分成 3 字节一块返回，和真实网络一样边收边存。"""

    async def body():
        for i in range(0, len(content), 3):
            yield content[i : i + 3]

    return httpx.Response(200, headers=headers, content=body())


def pdf(_: httpx.Request) -> httpx.Response:
    return reply(b"%PDF-1.7 ok")


async def test_download_pins_checked_address(tmp_path):
    got, hit = await fetch("https://ok.example.com/a.pdf", tmp_path / "f", pdf)
    assert got.size == 11 and hit == ["93.184.216.34"]
    assert (tmp_path / "f").read_bytes() == b"%PDF-1.7 ok"


@pytest.mark.parametrize("host", [h for h in DNS if h != "ok.example.com"])
async def test_download_blocks_inner_addresses(tmp_path, host):
    """直接指向、或经跳转指向非公网地址：拒绝，且没有连过去。"""
    assert await fetch(f"https://{host}/a.pdf", tmp_path / "f", pdf) == ("BLOCKED", [])

    def redirect(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": f"http://{host}/a.pdf"})

    got = await fetch("https://ok.example.com/a.pdf", tmp_path / "f", redirect)
    assert got == ("BLOCKED", ["93.184.216.34"])


async def test_link_gone():
    """只有明确 404 / 410 才算失效；连不上、内网地址不算（内网地址也不会去连）。"""

    async def gone(url: str, status: int) -> bool:
        t = httpx.MockTransport(lambda _: httpx.Response(status))
        return await download.link_gone(url, resolve=resolve, transport=t)

    assert await gone("https://ok.example.com/a.pdf", 404)
    assert not await gone("https://ok.example.com/a.pdf", 200)
    assert not await gone("https://ok.example.com/a.pdf", 503)
    assert not await gone("https://inner.example.com/a.pdf", 404)


async def test_download_allowed_net(tmp_path, monkeypatch):
    """本机代理的假地址段要写进配置才放行，其他内网地址仍然拒绝。"""
    monkeypatch.setattr(get_settings(), "rules_download_allow_nets", "198.18.0.0/15")
    got, _ = await fetch("https://fake.example.com/a.pdf", tmp_path / "f", pdf)
    assert got.size == 11
    assert (await fetch("https://inner.example.com/", tmp_path / "g", pdf))[0] == "BLOCKED"


async def test_download_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "MAX_BYTES", 20)
    monkeypatch.setattr(download, "TOTAL_SECONDS", 0.2)

    async def slow(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    def gz(_: httpx.Request) -> httpx.Response:
        return reply(b"%PDF-1.7", **{"content-encoding": "gzip"})

    cases = {
        "TOO_BIG": lambda _: reply(b"%PDF-" + b"x" * 30),
        "NOT_PDF": lambda _: reply(b"<html>"),
        "GONE": lambda _: httpx.Response(404),
        "UNREACHABLE": lambda _: httpx.Response(503),
    }
    url = "https://ok.example.com/a.pdf"
    for reason, handler in cases.items():
        assert (await fetch(url, tmp_path / "f", handler))[0] == reason
    assert (await fetch(url, tmp_path / "f", lambda _: reply(b"")))[0] == "NOT_PDF"
    assert (await fetch(url, tmp_path / "f", gz))[0] == "NOT_PDF"

    async def go(*_: Any) -> httpx.Response:
        return await slow(*_)

    with pytest.raises(download.DownloadError):
        await download.download_pdf(
            url, tmp_path / "f", resolve=resolve, transport=httpx.MockTransport(go)
        )
    loop = lambda _: httpx.Response(302, headers={"location": url})  # noqa: E731
    got, hit = await fetch(url, tmp_path / "f", loop)
    assert got == "UNREACHABLE" and len(hit) == 6
