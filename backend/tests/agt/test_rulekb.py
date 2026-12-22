"""S24c 工作台建库卡片（AGT-10）。"""

from typing import Any

import pytest

from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.core.config import get_settings
from tests.agt.test_workbench import ask, card_entries, entries, new_session, upload
from tests.gam.helpers import MANAGER
from tests.plt.helpers import client
from tests.rul import pdfs
from tests.rul.helpers import Setup, setup


@pytest.fixture
async def st(monkeypatch, tmp_path) -> Setup:
    monkeypatch.setattr(get_settings(), "agt_file_dir", str(tmp_path))
    agent.reset()
    out = await setup()
    yield out
    agent.reset()


async def propose(sid: str, name: str = "星港商人") -> list[dict[str, Any]]:
    agent.script = [ToolCall("k", "propose_rule_kb", {"name": name}), "好了"]
    await ask(sid, "用规则书建库")
    return await card_entries(sid)


async def test_card_lists_uploads_with_page_info(st: Setup):
    """AC-02、AC-05：卡片写明页数、扫描页和复制限制；没确认就没有任务和来源。"""
    sid = await new_session()
    await upload(sid, "星港商人.pdf", pdfs.make([*pdfs.BOOK, ""], no_copy=True))
    await upload(sid, "锁.pdf", pdfs.make(pdfs.BOOK, password="x"))
    (card,) = await propose(sid)
    d = card["display"]
    assert d["pick"] == 0 and len(d["titles"][0]["editions"]) == 1
    docs = {x["name"]: x for x in d["docs"]}
    assert docs["星港商人"] | {"file_id": 0} == {
        "file_id": 0,
        "kind": "RULEBOOK",
        "name": "星港商人",
        "pages": 3,
        "scanned": 1,
        "copy_limited": True,
        "problem": None,
    }
    assert docs["锁"]["problem"] == "PASSWORD"
    async with client(MANAGER) as c:
        assert (await c.get("/api/v1/agt/wb/jobs")).json() == []
        assert (await c.get("/api/v1/rul/sources")).json() == []


async def test_no_files_no_card(st: Setup):
    sid = await new_session()
    assert await propose(sid) == []
    step = [e["data"] for e in await entries(sid) if e["kind"] == "STEP"][-1]
    assert step["error"] == "NO_SOURCE"
    assert await propose(sid, "没有这款游戏") == []
