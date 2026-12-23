"""S29 T04 建整本规则：分段、易错点、译名、可疑处、扩展、中英文选择、长度上限。规则为自编。"""

import re
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.agt.models import AgtJob
from app.agt.service import jobs
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.schemas import EditionIn
from app.plt.models import AuditLog
from app.rul.adapters import mock_build, ocr
from app.rul.adapters.llm import mock
from app.rul.models import (
    WHOLE,
    RuleChunk,
    RuleKb,
    RulePatch,
    RuleSection,
    RuleSynonym,
    RuleTest,
)
from app.rul.service import build, compose, drafting
from app.rul.service.texts import squash
from tests.gam.helpers import CLERK, MANAGER, title_in
from tests.plt.helpers import client
from tests.rul import pdfs
from tests.rul.helpers import Setup, setup
from tests.rul.test_build import built, count, job_of, pages, post, session_with, upload
from tests.rul.test_library import call

ZH = "目标\n先造好五座灯塔的玩家获胜。\n装货\n每回合最多装三箱货到自己的船上。"


@pytest.fixture
async def st(monkeypatch, tmp_path) -> Any:
    monkeypatch.setattr(get_settings(), "agt_file_dir", str(tmp_path))
    ocr.mock.reset()
    yield await setup()
    await jobs.join_all()
    mock.reset()
    ocr.mock.reset()


async def rows(model: Any, kb_id: Any) -> list[Any]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(model).where(model.kb_id == kb_id).order_by(model.id)))


# ---------- 分段 ----------


def test_segments_keep_every_character():
    """AC-09：每段有页码和编号，合起来一个字不少；条款、表格、空行处切开。"""
    text = pages(
        "3\n2.1 Cards\nDraw from the deck. If it is empty, shuffle.\n"
        "2.1.1 Birds. Treat a bird as any suit you need.\n"
        "Hand limit\nYou may keep five cards at the end of your turn.",
        "价格表如下，按公司规模查表得到股价。\n\n船数 | 价格\n2 | 200\n3 | 300\n\n"
        "下一段说明从这里开始，讲的是分红的办法。\n7",
    )
    out = compose.split("D1", "R", text, "E1")
    assert squash("".join(x.text for x in out)) == squash("".join(p.text for p in text))
    assert [x.code for x in out] == ["R1-1", "R1-2", "R1-3", "R2-1", "R2-2", "R2-3"]
    assert [x.title for x in out][2] == "Hand limit"
    assert out[1].text.startswith("2.1.1") and out[4].text == "船数 | 价格\n2 | 200\n3 | 300"
    assert out[5].text.endswith("\n7")  # 页码并进上一段，不单独成段
    assert {x.ext for x in out} == {"E1"}


def test_long_text_is_cut_at_sentence_ends():
    lines = [f"第{i}条规则写在这一行里面，说明要怎么做。" for i in range(60)]
    out = compose.segments("\n".join(lines))
    assert len(out) > 5 and "\n".join(out) == "\n".join(lines)
    assert max(map(len, out)) <= compose.SEGMENT_MAX
    # 一直没有句号也不会无限长
    out = compose.segments("\n".join(["没有句号的一行文字"] * 300))
    assert max(map(len, out)) <= compose.SEGMENT_MAX * 1.3


def test_prefixes_are_unique():
    kinds = ["RULEBOOK", "RULEBOOK", "ERRATA", "RULEBOOK", "FAQ", "REPLY"]
    assert compose.prefixes(kinds) == ["R", "RB", "E", "RC", "F", "A"]


# ---------- 程序核对 ----------


def _home() -> dict[str, drafting.Section]:
    a = drafting.Section("R1-1", "D1", 1, "", "分红时第二大股东得到五成，按 100 元向上取整。")
    b = drafting.Section("R2-1", "D1", 2, "", "并列时合并两份奖金再平分。")
    return {"R1-1": a, "R2-1": b}


@pytest.mark.parametrize(
    ("text", "quote", "refs", "ok"),
    [
        ("分红按 100 元向上取整", "按 100 元向上取整", ["R1-1"], True),
        ("分红按 50 元向上取整", "按 100 元向上取整", ["R1-1"], False),  # 数字和原文不符
        ("分红按 100 元向上取整", "向上取整到整千", ["R1-1"], False),  # 引文不在原文里
        ("分红按 100 元向上取整", "按 100 元向上取整", ["R9-9"], None),  # 没有依据
    ],
)
def test_ac10_pitfalls_need_basis(text: str, quote: str, refs: list[str], ok: bool | None):
    row = {"text": text, "example": "750 元记作 800 元。", "refs": refs, "quote": quote}
    got = compose.pitfalls({"patches": [row]}, _home(), {"D1": "规则书"})
    assert [p.ok for p in got] == ([] if ok is None else [ok])
    if ok:  # 例子里算出来的数字不在原文里，由另一次调用验算，不算对不上
        assert got[0].text == "分红按 100 元向上取整。例如：750 元记作 800 元。"
        assert got[0].basis == "规则书第 1 页"


def test_too_long_pitfall_waits_for_staff():
    row = {
        "text": "按 100 元",
        "example": "长" * 400,
        "refs": ["R1-1"],
        "quote": "按 100 元向上取整",
    }
    (p,) = compose.pitfalls({"patches": [row]}, _home(), {"D1": "规则书"})
    assert not p.ok and len(p.text) == drafting.PATCH_MAX


def test_terms_and_points():
    found = [
        {"term": "股东", "aliases": ["大股东", "老板", "股东"]},
        {"term": "奖金", "aliases": ["分红款", "老板"]},  # "老板"指两样东西，都不要
        {"term": "没出现过", "aliases": ["编的"]},
    ]
    text = squash("".join(x.text for x in _home().values()))
    assert compose.terms({"synonyms": found}, text) == {"股东": ["大股东"], "奖金": ["分红款"]}
    row = {"text": "没写三人并列怎么分", "refs": ["R2-1", "R8-8"]}
    (p,) = compose.points({"points": [row, {"text": "x", "refs": []}]}, _home(), {"D1": "书"})
    assert (p.kind, p.ok, p.sections) == ("UNCLEAR", False, ["R2-1"])


# ---------- 整个流程（模拟模型） ----------


async def test_build_makes_whole_book(st: Setup, monkeypatch):
    """AC-09、AC-13：建出新格式；勘误放原文；资料放在每次调用的最前面且一字不变。"""
    real, systems = mock_build.reply, []

    def script(system: str, user: str) -> Any:
        if user.startswith(("任务：", "你在为桌游店写")):
            systems.append(system)
        if '{"synonyms":[' in user:
            return {"synonyms": [{"aliases": ["箱子"], "term": "crates"}]}
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", script)
    sid, book = await session_with(pdfs.make(pdfs.BOOK))
    _, fix = await session_with(pdfs.make(["Errata\nYou may load up to 4 crates, not 3 crates."]))
    docs = [upload(fix, kind="ERRATA", name="勘误", version="2026-01"), upload(book)]
    job = await job_of(await post(st, docs))
    assert job.status == "DONE", job.error
    assert job.result["passed"] and job.result["terms"] == 1
    assert len(systems) >= 8 and len(set(systems)) == 1
    assert "# 规则书：星港商人 规则书" in systems[0]
    assert systems[0].index("# 勘误：勘误（版本：2026-01）") > systems[0].index("[R2-1]")

    kb_id = job.result["kb_id"]
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, uuid.UUID(kb_id))
        assert (kb.format, kb.embed_model, kb.includes) == (WHOLE, None, [])
    assert await count(RuleChunk, RuleChunk.kb_id == uuid.UUID(kb_id)) == 0
    codes = [x.code for x in await rows(RuleSection, kb_id)]
    assert codes[0] == "R1-1" and codes[-1] == "E1-1"
    assert [(x.term, x.aliases) for x in await rows(RuleSynonym, kb_id)] == [("crates", ["箱子"])]
    # 易错点核对过就能用；没写清楚的地方一律等店长处理
    status = {(p.kind, p.status) for p in await rows(RulePatch, kb_id)}
    assert status == {("PITFALL", "AUTO"), ("UNCLEAR", "PENDING")}
    tests = [t.question for t in await rows(RuleTest, kb_id)]
    assert len(tests) >= 36 and sum("组合" in q for q in tests) >= 6

    d = (await call("GET", f"/kbs/{kb_id}")).json()
    assert d["tested"] and d["format"] == WHOLE
    r = await call("PUT", f"/kbs/{kb_id}/synonyms", {"synonyms": []})
    assert r.status_code < 300 and not r.json()["tested"]  # AC-13：改了译名，测试作废


async def test_ac10_failed_check_is_rewritten_once(st: Setup, monkeypatch):
    """核对没通过的带着原因重写一次再核对；仍不通过的留给店长，不用于回答。"""
    real, fixes = mock_build.reply, []

    def script(system: str, user: str) -> Any:
        if user.startswith(compose.VERIFY) and "它列出的编号" in user:
            items = re.split(r"第 \d+ 条说明：", user)[1:]
            first = len(items) == 3  # 第一轮：只有第 1 条通过；第二轮：只有改好的通过
            return {
                "results": [
                    {"n": i, "ok": i == 1 if first else "改好了" in x, "reason": "漏了例外"}
                    for i, x in enumerate(items, start=1)
                ]
            }
        got = real(system, user)
        if "这次只重写" in user:
            fixes.append(user)
            if len(fixes) == 1:
                got["patches"][0]["text"] = "改好了"
        return got

    monkeypatch.setattr(mock_build, "reply", script)
    kb_id = (await built(st)).result["kb_id"]
    assert len(fixes) == 2 and all("核对意见：漏了例外" in x for x in fixes)
    found = [p for p in await rows(RulePatch, kb_id) if p.kind == "PITFALL"]
    assert [p.status for p in found].count("PENDING") == 1
    assert [p.status for p in found if p.text == "改好了"] == ["AUTO"]


async def expansion(st: Setup) -> Any:
    async with UnitOfWork() as s:
        title = await gam.create_title(
            s, title_in("风暴海", kind="EXPANSION", base_title_id=st.kb.title_id), actor=MANAGER
        )
        return await gam.create_edition(
            s, EditionIn(title_id=title.id, name="中文版", language="中文"), actor=MANAGER
        )


async def test_expansions(st: Setup):
    """AC-07：扩展的段落标明属于哪个扩展，每个扩展至少一题；店里没登记的扩展也能写名称。"""
    ed = await expansion(st)
    _, base = await session_with(pdfs.make(pdfs.BOOK))
    _, storm = await session_with(pdfs.make(["Whirlpool\nShips beside a whirlpool lose 1 crate."]))
    _, ice = await session_with(pdfs.make(["Iceberg\nShips cannot enter a space with an iceberg."]))
    known = upload(storm, name="风暴海规则") | {"expansion": {"edition_id": str(ed.id)}}
    other = upload(ice, name="冰海规则") | {"expansion": {"name": "冰海"}}
    job = await job_of(await post(st, [known, upload(base), other]))
    assert job.status == "DONE", job.error
    kb_id = job.result["kb_id"]
    d = (await call("GET", f"/kbs/{kb_id}")).json()
    of = {x["name"]: x for x in d["includes"]}
    assert of["风暴海"]["edition_id"] == str(ed.id) and of["冰海"]["edition_id"] is None
    exts = {x.text.split("\n")[0]: x.ext for x in await rows(RuleSection, kb_id)}
    assert exts["Whirlpool"] == of["风暴海"]["key"] and exts["Iceberg"] == of["冰海"]["key"]
    assert exts["Goal"] is None
    own = {x.code for x in await rows(RuleSection, kb_id) if x.ext}
    asked = [t for t in await rows(RuleTest, kb_id) if "扩展" in t.question]
    assert len(asked) >= 2 and all(set(t.refs) <= own for t in asked)

    # 只有扩展的规则书、不属于这款桌游的扩展、两样都填：都不行
    r = await post(st, [known])
    assert r.json()["code"] == "RUL_BUILD_NO_BOOK", r.text
    wrong = upload(storm) | {"expansion": {"edition_id": str(st.edition.id)}}
    assert (await post(st, [upload(base), wrong])).json()["code"] == "RUL_EDITION_NOT_FOUND"
    both = upload(storm) | {"expansion": {"edition_id": str(ed.id), "name": "x"}}
    assert (await post(st, [both])).status_code == 422


async def two_books(st: Setup) -> AgtJob:
    ocr.mock.texts = [ZH]
    _, en = await session_with(pdfs.make(pdfs.BOOK))
    _, zh = await session_with(pdfs.make([""]))
    docs = [upload(en, name="英文规则"), upload(zh, name="中文规则", language="中文")]
    return await job_of(await post(st, docs))


async def test_ac11_pick_between_languages(st: Setup, monkeypatch):
    """AC-11：同时选了中英文规则书，列出差别，店长选定后才继续；重试不会跳过。"""
    job = await two_books(st)
    assert (job.status, job.error) == ("FAILED", "PICK_BOOK")
    assert await count(RuleKb) == 1
    url = f"/api/v1/agt/wb/jobs/{job.id}/rule-book"
    async with client(MANAGER) as c:
        got = (await c.get(url)).json()
        assert (got["zh"], got["other"], got["book"]) == (["中文规则"], ["英文规则"], None)
        assert got["diffs"][0]["topic"] == "示例差别" and got["diffs"][0]["zh_at"]
        assert (await c.post(url, json={"book": "JA"})).status_code == 422
        calls = len(mock.calls)
        await c.post(f"/api/v1/agt/wb/jobs/{job.id}/retry")
        await jobs.join_all()
        assert len(mock.calls) == calls  # 没选就重试：仍停下，也不重复付费
    async with client(CLERK) as c:
        assert (await c.get(url)).status_code == 403
        assert (await c.post(url, json={"book": "ZH"})).status_code == 403

    real, asked = mock_build.reply, []

    def script(system: str, user: str) -> Any:
        if '{"synonyms":[' in user:
            asked.append((system, user))
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", script)
    async with client(MANAGER) as c:
        assert (await c.post(url, json={"book": "ZH"})).status_code == 200
        await jobs.join_all()
        assert (await c.post(url, json={"book": "OTHER"})).json()["code"] == "RUL_BUILD_CHOSEN"
    async with UnitOfWork() as s:
        done = await s.get(AgtJob, job.id)
        assert done.status == "DONE", done.error
        log = await s.scalar(select(AuditLog).where(AuditLog.action == "rul.build.pick_book"))
        assert log.after == {"book": "ZH"}
    kb_id = done.result["kb_id"]
    text = "".join(x.text for x in await rows(RuleSection, kb_id))
    assert squash(text) == squash(ZH)
    # 没选中的那份只用来收集叫法
    ((system, user),) = asked
    assert "lighthouses" not in system and "lighthouses" in user


async def test_same_language_needs_no_choice(st: Setup):
    """中文规则加英文勘误、或扩展只有英文版，都不用选。"""
    ocr.mock.texts = [ZH * 3]
    _, zh = await session_with(pdfs.make([""]))
    _, en = await session_with(pdfs.make(["Iceberg\nShips cannot enter a space with an iceberg."]))
    ext = upload(en, name="冰海规则") | {"expansion": {"name": "冰海"}}
    job = await job_of(await post(st, [upload(zh, language="中文"), ext]))
    assert job.status == "DONE", job.error


async def test_ac12_book_too_long(st: Setup, monkeypatch):
    """AC-12：超过长度上限不能建库，也不花钱。"""
    monkeypatch.setattr(build, "PACK_TOKENS", 50)
    job = await built(st)
    assert (job.status, job.error) == ("FAILED", "BOOK_TOO_LONG")
    assert mock.calls == [] and await count(RuleKb) == 1


async def test_designer_reply_waits_for_staff(st: Setup):
    """设计师的回复不进正文，写成待确认的补丁卡。"""
    _, book = await session_with(pdfs.make(pdfs.BOOK))
    _, reply = await session_with(pdfs.make(["You may keep crates when a storm is rolled twice."]))
    docs = [upload(book), upload(reply, kind="REPLY", name="作者回复")]
    job = await job_of(await post(st, docs))
    assert job.status == "DONE", job.error
    kb_id = job.result["kb_id"]
    assert not any("rolled twice" in x.text for x in await rows(RuleSection, kb_id))
    (p,) = [p for p in await rows(RulePatch, kb_id) if p.kind == "FAQ"]
    assert (p.status, p.source_level, p.sections) == ("PENDING", "B", ["R1-1"])


async def test_added_figure_follows_page_numbering(st: Setup):
    lost = {"table": False, "box": [100, 100, 900, 400], "text": ""}
    page = ocr.OcrPage("Harbour tax\nPay 1 coin when leaving the harbour.", False, [lost])
    ocr.mock.texts = [page, "2 | 200"]
    job = await built(st, pdfs.make([*pdfs.BOOK, ""]))
    path = f"/kbs/{job.result['kb_id']}"
    (fig,) = (await call("GET", path)).json()["figures"]
    body = {"title": "价格表", "text": "2 艘船时 200 元"}
    d = (await call("POST", f"{path}/figures/{fig['id']}", body)).json()
    assert d["sections"][-1]["code"] == "R3-2"


async def test_sections_in_book_order_and_untitled_edit(st: Setup):
    """AC-09：第 10 页排在第 2 页后面，补录的图表插回所在页；没有标题的段落也能改错字。"""
    pages = [f"Rule {i}\nOn page {i} each player takes {i} coins." for i in range(1, 12)]
    path = f"/kbs/{(await built(st, pdfs.make(pages))).result['kb_id']}"
    found = [x["page"] for x in (await call("GET", path)).json()["sections"]]
    assert found == sorted(found) and found[-1] == 11
    body = {"title": "", "text": "On page 1 each player takes 9 coins."}
    r = await call("PUT", f"{path}/sections/R1-1", body)
    assert r.status_code == 200, r.text
    first = r.json()["sections"][0]
    assert (first["code"], first["title"], "NOT_TESTED" in r.json()["blockers"]) == (
        "R1-1",
        "",
        True,
    )


async def test_unknown_job_has_no_choice(st: Setup):
    job = await built(st)  # 只有一份规则书，没有要选的
    async with client(MANAGER) as c:
        r = await c.get(f"/api/v1/agt/wb/jobs/{job.id}/rule-book")
        assert (r.status_code, r.json()["code"]) == (404, "RUL_BUILD_NO_CHOICE")
        assert (await c.get(f"/api/v1/agt/wb/jobs/{uuid.uuid4()}/rule-book")).status_code == 404
