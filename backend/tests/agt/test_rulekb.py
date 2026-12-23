"""S24c 工作台建库卡片（AGT-10）。"""

import uuid
from typing import Any

import pytest

from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.agt.service import files
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.schemas import EditionIn
from app.rul import service as rul
from tests.agt.test_workbench import ask, card_entries, entries, new_session, upload
from tests.gam.helpers import MANAGER, title_in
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


async def test_card_offers_expansions_and_their_sources(st: Setup):
    """S29：列出店里登记的扩展，扩展单独保存过的资料也能选。"""
    async with UnitOfWork() as s:
        title = await gam.create_title(
            s, title_in("风暴海", kind="EXPANSION", base_title_id=st.kb.title_id), actor=MANAGER
        )
        ed = await gam.create_edition(
            s, EditionIn(title_id=title.id, name="中文版", language="中文"), actor=MANAGER
        )
    sid = await new_session()
    fid = (await upload(sid, "风暴海.pdf", pdfs.make(pdfs.BOOK))).json()["id"]
    async with UnitOfWork() as s:
        row = await files.mine(s, uuid.UUID(fid), MANAGER)
        info = {"kind": "RULEBOOK", "name": "风暴海规则", "publisher": "甲", "language": "英文"}
        data = rul.RuleUploadIn(title_id=title.id, version=None, license="官网公开", **info)
        source = await rul.add_source_file(s, data, files.path_of(row), actor=MANAGER)
    (card,) = await propose(sid)
    d = card["display"]
    (t,) = [x for x in d["titles"] if x["id"] == str(st.kb.title_id)]
    want = {"id": str(ed.id), "title_id": str(title.id), "name": "风暴海"}
    assert t["expansions"] == [want | {"edition": "中文版", "language": "中文"}]
    assert (str(source), str(title.id)) in [
        (x.get("source_id"), x.get("title_id")) for x in d["docs"]
    ]


async def test_no_files_no_card(st: Setup):
    sid = await new_session()
    assert await propose(sid) == []
    step = [e["data"] for e in await entries(sid) if e["kind"] == "STEP"][-1]
    assert step["error"] == "NO_SOURCE"
    assert await propose(sid, "没有这款游戏") == []
