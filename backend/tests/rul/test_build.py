"""S24c 规则书建库：流程、断点、费用上限、程序核对。只用模拟模型和自编规则，不联网。"""

import json
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update

from app.agt.models import AgtJob
from app.agt.service import jobs
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.plt.models import AuditLog
from app.rul.adapters import mock_build, ocr, pdf
from app.rul.adapters.llm import LlmError, mock
from app.rul.models import (
    RuleBuild,
    RuleBuildCall,
    RuleKb,
    RulePage,
    RuleSection,
    RuleSource,
    RuleTest,
)
from app.rul.service import build, compose, drafting
from app.rul.service.budget import ledger
from app.rul.service.settings import get_settings as rul_settings
from app.str import service as str_service
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul import pdfs
from tests.rul.helpers import Setup, configure, setup
from tests.rul.test_library import call

BUILDS = "/api/v1/agt/wb/rule-builds"


@pytest.fixture
async def st(monkeypatch, tmp_path) -> Setup:
    monkeypatch.setattr(get_settings(), "agt_file_dir", str(tmp_path))
    ocr.mock.reset()
    out = await setup()
    yield out
    await jobs.join_all()
    mock.reset()
    ocr.mock.reset()


async def session_with(data: bytes, name: str = "book.pdf") -> tuple[str, str]:
    async with client(MANAGER) as c:
        sid = (await c.post("/api/v1/agt/wb/sessions", json={})).json()["id"]
        r = await c.post(
            f"/api/v1/agt/wb/sessions/{sid}/files", params={"name": name}, content=data
        )
    assert r.status_code == 201, r.text
    return sid, r.json()["id"]


def upload(file_id: str, **kw: Any) -> dict[str, Any]:
    info = {
        "kind": "RULEBOOK",
        "name": "星港商人 规则书",
        "publisher": "示例出版社",
        "language": "英文",
        "license": "出版社许可本店使用",
    }
    return {"file_id": file_id, "upload": info | kw}


async def post(st: Setup, docs: list[Any], *, key: str = "", by: Any = MANAGER, **kw: Any) -> Any:
    body = {"title_id": str(st.kb.title_id), "edition_id": str(st.edition.id), "docs": docs, **kw}
    async with client(by) as c:
        return await c.post(BUILDS, json=body, headers={"Idempotency-Key": key or str(new_id())})


async def job_of(r: Any) -> AgtJob:
    assert r.status_code == 200, r.text
    await jobs.join_all()
    async with UnitOfWork() as s:
        job = await s.get(AgtJob, uuid.UUID(r.json()["id"]))
        assert job is not None
        return job


async def built(st: Setup, data: bytes | None = None, **kw: Any) -> AgtJob:
    _, fid = await session_with(data or pdfs.make(pdfs.BOOK))
    return await job_of(await post(st, [upload(fid)], **kw))


async def count(model: Any, *where: Any) -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where)) or 0


async def test_build_makes_tested_draft(st: Setup):
    """AC-01、04、06：上传的 PDF 建成草稿，小节原文不变，44 道题都测过，没有自动发布。"""
    job = await built(st)
    assert job.status == "DONE", job.error
    res = job.result
    assert res["tests"] == 44 and res["passed"] is True, res
    assert res["ocr_pages"] == []
    assert res["lesson"] == 6  # S24b、S31：顺带起草讲解
    kb_id = uuid.UUID(res["kb_id"])
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        assert (kb.status, kb.version_no, kb.tested_revision) == ("DRAFT", 2, kb.revision)
        texts = list(
            await s.scalars(
                select(RuleSection.text)
                .where(RuleSection.kb_id == kb_id)
                .order_by(RuleSection.code)
            )
        )
        src = await s.scalar(select(RuleSource))
        assert (src.url, src.basis, src.level) == (None, "店长上传", "A")
        live = await s.get(RuleKb, st.kb.id)
        assert live.status == "PUBLISHED"
        # AC-15：审计里没有原文
        logs = list(await s.scalars(select(AuditLog).where(AuditLog.action.like("rul.%"))))
        assert not any("lighthouse" in str(x.after) for x in logs)
        report = await s.scalar(select(RuleBuild.report))
    whole = "".join("".join(t.split()) for t in texts)
    assert whole == "".join("".join(p.split()) for p in pdfs.BOOK)
    assert "lighthouse" not in json.dumps([report, job.params, job.result])
    assert await count(RuleBuildCall) == 0
    assert await count(RuleTest, RuleTest.kb_id == kb_id, RuleTest.model_grade.is_(None)) == 0


async def test_same_card_builds_once(st: Setup):
    """AC-02：同一张卡片重复确认只有一个任务；同一份文件只登记一次来源。"""
    _, fid = await session_with(pdfs.make(pdfs.BOOK))
    a = await post(st, [upload(fid)], key="card-1")
    b = await post(st, [upload(fid)], key="card-1")
    assert a.json()["id"] == b.json()["id"]
    await jobs.join_all()
    await job_of(await post(st, [upload(fid)]))
    assert await count(RuleSource) == 1
    assert await count(AgtJob) == 2


async def test_scanned_pages_go_to_ocr_once(st: Setup):
    """AC-03：只识别没有文字的页；再次建库用存下的文字，不重复付费。"""
    ocr.mock.texts = ["Harbour tax\nPay 1 coin whenever you leave the harbour area."]
    _, fid = await session_with(pdfs.make([*pdfs.BOOK, ""]))
    job = await job_of(await post(st, [upload(fid)]))
    assert job.status == "DONE", job.error
    assert job.result["ocr_pages"] == ["星港商人 规则书 第 3 页"]
    assert ocr.mock.calls == [1]
    async with UnitOfWork() as s:
        page = await s.scalar(select(RulePage).where(RulePage.page == 3))
        assert page.ocr and "Harbour tax" in page.text
    job = await job_of(await post(st, [upload(fid)]))
    assert job.status == "DONE" and ocr.mock.calls == [1]


async def test_figures_must_be_handled(st: Setup):
    """整页识别跳过的插图单独再读一次；店长处理完才能发布，补录的内容进入规则库。"""
    table = {"table": True, "box": [100, 500, 900, 700], "text": "1 | 2"}
    lost = {"table": False, "box": [100, 100, 900, 400], "text": ""}
    page = ocr.OcrPage("Harbour tax\nPay 1 coin when leaving.\n1 | 2", False, [lost, table])
    ocr.mock.texts = [page, "船数 | 价格\n2 | 200"]
    _, fid = await session_with(pdfs.make([*pdfs.BOOK, ""]))
    job = await job_of(await post(st, [upload(fid)]))
    assert job.status == "DONE", job.error
    assert job.result["figures"] == 2 and ocr.mock.calls == [1, 1]
    path = f"/kbs/{job.result['kb_id']}"
    d = (await call("GET", path)).json()
    assert d["blockers"][0] == "FIGURES"
    a, b = d["figures"]
    assert (a["is_table"], a["page"], a["text"]) == (False, 3, "船数 | 价格\n2 | 200")
    assert b["is_table"] and b["status"] is None
    r = await call("POST", f"{path}/publish")
    assert (r.status_code, r.json()["code"]) == (409, "RUL_KB_FIGURES")

    img = await call("GET", f"{path}/figures/{a['id']}/image")
    assert img.headers["content-type"] == "image/jpeg" and img.content[:2] == b"\xff\xd8"
    assert (await call("GET", f"{path}/figures/{a['id']}/image", by=CLERK)).status_code == 403

    assert (await call("POST", f"{path}/figures/{a['id']}", {"title": "x"})).status_code == 422
    d = (await call("POST", f"{path}/figures/{b['id']}", {})).json()  # 核对过，内容没变
    assert d["tested"] and d["blockers"][0] == "FIGURES"
    body = {"title": "价格表", "text": "2 艘船时 200 元"}
    d = (await call("POST", f"{path}/figures/{a['id']}", body)).json()
    assert [x["status"] for x in d["figures"]] == ["ADDED", "DONE"]
    assert not d["tested"] and "FIGURES" not in d["blockers"]
    new = d["sections"][-1]
    assert (new["title"], new["text"], new["page"]) == ("价格表", "2 艘船时 200 元", 3)
    r = await call("POST", f"{path}/figures/{a['id']}", body)
    assert r.json()["code"] == "RUL_FIGURE_HANDLED"

    # 复制时带上处理结果；再次建库用存下的识别结果，不重复付费
    new_id_ = (await call("POST", f"{path}/copy")).json()["id"]
    d = (await call("GET", f"/kbs/{new_id_}")).json()
    assert [x["status"] for x in d["figures"]] == ["ADDED", "DONE"]
    job = await job_of(await post(st, [upload(fid)]))
    assert job.result["figures"] == 2 and ocr.mock.calls == [1, 1]


@pytest.mark.parametrize(
    ("spot", "found"),
    [
        ((50, 100, 500, 300), True),  # 约 30%
        ((100, 100, 230, 230), True),  # 刚过 10%
        ((100, 100, 210, 210), False),  # 不到 10%
        ((40, 700, 30, 30), False),  # 小图标
        ((0, 0, 595, 842), False),  # 整页底图
        ((-50, -50, 800, 1000), False),  # 超出页面的底图，只算页面里的部分
        ((400, 100, 595, 300), True),  # 一半在页面外，页面里的部分约 12%
    ],
)
def test_large_pictures(tmp_path, spot, found):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdfs.make(pdfs.BOOK, images={2: [spot]}))
    assert list(pdf.pictures(path, [1, 2], 10, 90)) == ([2] if found else [])


def test_picture_places(tmp_path):
    """坐标和截图一致：左上角为原点；旋转的页、组合图形里的图片也对；套在里面的不重复列。"""
    path = tmp_path / "a.pdf"

    def near(box: list[int], want: list[int]) -> bool:
        return all(abs(a - b) <= 2 for a, b in zip(box, want, strict=True))

    # 左下角，宽一半、高四分之一
    spot = (0, 0, 298, 210)
    path.write_bytes(pdfs.make(pdfs.BOOK, images={1: [spot, (10, 10, 250, 190)]}))
    [box] = pdf.pictures(path, [1], 10, 90)[1]
    assert near(box, [0, 750, 500, 1000])
    path.write_bytes(pdfs.make(pdfs.BOOK, images={1: [spot]}, rotate=90))
    [box] = pdf.pictures(path, [1], 10, 90)[1]
    assert near(box, [0, 0, 250, 500])
    path.write_bytes(pdfs.make(pdfs.BOOK, images={1: [(0, 0, 149, 105)]}, form="2 0 0 2 0 0"))
    [box] = pdf.pictures(path, [1], 10, 90)[1]
    assert near(box, [0, 750, 500, 1000])


async def test_pictures_on_text_pages(st: Setup):
    """S29-AC-20：有文字的页里的大图列为待处理，不自动识别；小图标、底图不列；扫描页照旧。"""
    ocr.mock.texts = ["Harbour tax\nPay 1 coin whenever you leave the harbour area."]
    icon, back, table = (40, 700, 30, 30), (0, 0, 595, 842), (50, 100, 500, 300)
    images = {1: [icon, back], 2: [back, icon, table], 3: [table]}
    _, fid = await session_with(pdfs.make([*pdfs.BOOK, ""], images=images))
    job = await job_of(await post(st, [upload(fid)]))
    assert job.status == "DONE", job.error
    assert job.result["figures"] == 1 and ocr.mock.calls == [1]  # 只识别了扫描页
    path = f"/kbs/{job.result['kb_id']}"
    d = (await call("GET", path)).json()
    [x] = d["figures"]
    assert (x["page"], x["is_table"], x["text"], x["status"]) == (2, False, "", None)
    assert d["blockers"][0] == "FIGURES"
    r = await call("POST", f"{path}/publish")
    assert r.json()["code"] == "RUL_KB_FIGURES"
    img = await call("GET", f"{path}/figures/{x['id']}/image")
    assert img.content[:2] == b"\xff\xd8"
    d = (await call("POST", f"{path}/figures/{x['id']}", {})).json()  # 不用补录
    assert d["tested"] and "FIGURES" not in d["blockers"]

    # 已经读过文字的规则书再次建库，也会列出来
    job = await job_of(await post(st, [upload(fid)]))
    assert job.result["figures"] == 1 and ocr.mock.calls == [1]


async def test_picture_limits_are_settings(st: Setup):
    """S29-AC-20：面积界线可以在后台改，之后的建库按新的算；下限要小于上限。"""
    _, fid = await session_with(pdfs.make(pdfs.BOOK, images={2: [(50, 100, 500, 300)]}))
    await configure(picture_min_percent=40)  # 这张约 30%
    job = await job_of(await post(st, [upload(fid)]))
    assert job.status == "DONE" and job.result["figures"] == 0
    await configure(picture_min_percent=5)
    job = await job_of(await post(st, [upload(fid)]))
    assert job.result["figures"] == 1
    old = (await call("GET", "/settings")).json()
    bad = old | {"picture_min_percent": 50, "picture_max_percent": 50}
    assert (await call("PUT", "/settings", bad)).status_code == 422


async def test_read_figure_on_demand(st: Setup):
    """S29-AC-21：店长点"识别"才发送这一块；结果只当草稿，不影响测试，不重复付费。"""
    _, fid = await session_with(pdfs.make(pdfs.BOOK, images={2: [(50, 100, 500, 300)]}))
    job = await job_of(await post(st, [upload(fid)]))
    path = f"/kbs/{job.result['kb_id']}"
    before = (await call("GET", path)).json()
    one = f"{path}/figures/{before['figures'][0]['id']}"

    async def spent() -> tuple[int, int]:
        async with UnitOfWork() as s:
            return await ledger().totals(s, await str_service.business_day(s))

    held, paid = await spent()
    assert ocr.mock.calls == [] and held == 0
    assert (await call("POST", f"{one}/read", by=CLERK)).status_code == 403

    ocr.mock.texts = [ocr.OcrError("SERVICE")]
    r = await call("POST", f"{one}/read")
    assert (r.status_code, r.json()["code"]) == (502, "RUL_FIGURE_OCR")
    assert await spent() == (0, paid)  # 对方没有计费

    ocr.mock.texts = ["1 | 2000"]
    d = (await call("POST", f"{one}/read")).json()
    assert d["figures"][0]["text"] == "1 | 2000" and d["figures"][0]["status"] is None
    assert d["tested"] and d["blockers"][0] == "FIGURES" and d["sections"] == before["sections"]
    async with UnitOfWork() as s:
        price = (await build.get_price(s)).price_ocr
        log = await s.scalar(select(AuditLog).where(AuditLog.action == "rul.kb.figure_read"))
    assert await spent() == (0, paid + price)
    assert log.after == {"position": 1, "cost_micro": price}  # 审计里没有识别的文字

    assert (await call("POST", f"{one}/read")).status_code == 200  # 已有草稿，不再识别
    assert ocr.mock.calls == [1, 1] and await spent() == (0, paid + price)
    await call("POST", one, {"title": "分红表", "text": "1 格 2000"})
    assert (await call("POST", f"{one}/read")).json()["code"] == "RUL_FIGURE_DONE"


def test_layout_output():
    """版面识别的原始输出：去掉标签；大插图和表格记下位置；小图标不算；合并的格子重复写出。"""
    raw = (
        "<｜ref｜>title<｜/ref｜><｜box｜>[[60, 50, 200, 80]]<｜/box｜> 抛售\n"
        "<｜ref｜>image<｜/ref｜><｜box｜>[[420, 460, 923, 754]]<｜/box｜>\n"
        "<｜ref｜>image<｜/ref｜><｜box｜>[[10, 10, 60, 60]]<｜/box｜>\n"
        "<｜ref｜>table<｜/ref｜><｜box｜>[[100, 800, 300, 850]]<｜/box｜> "
        '<table><tr><td rowspan="2">船</td><td colspan="2">分红</td></tr>'
        "<tr><td>1</td><td>2 &amp; 3</td></tr></table>\n"
        "<｜ref｜>text<｜/ref｜><｜box｜>[[60, 90, 400, 120]]<｜/box｜> 卖 3 股。"
    )
    rows = "船 | 分红 | 分红\n船 | 1 | 2 & 3"
    assert ocr.clean(raw) == f"抛售\n\n{rows}\n\n卖 3 股。"
    assert ocr.regions(raw) == [
        {"table": False, "box": [420, 460, 923, 754], "text": ""},
        {"table": True, "box": [100, 800, 300, 850], "text": rows},
    ]


async def test_no_text_at_all(st: Setup):
    ocr.mock.texts = ["", ""]
    job = await built(st, pdfs.make(["", ""]))
    assert (job.status, job.error) == ("FAILED", "NO_TEXT")


async def test_refuses_what_cannot_be_built(st: Setup):
    """AC-05、AC-13：没权限、别人的文件、只有勘误、密码、没有授权确认。"""
    _, fid = await session_with(pdfs.make(pdfs.BOOK))
    assert (await post(st, [upload(fid)], by=CLERK)).status_code == 403
    assert (await post(st, [upload(str(new_id()))])).status_code == 404
    r = await post(st, [upload(fid, kind="FAQ")])
    assert r.json()["code"] == "RUL_BUILD_NO_BOOK", r.text
    _, locked = await session_with(pdfs.make(pdfs.BOOK, password="x"))
    r = await post(st, [upload(locked)])
    assert r.json()["code"] == "RUL_PDF_PASSWORD"
    _, bad = await session_with(b"%PDF-1.4 broken")
    assert (await post(st, [upload(bad)])).json()["code"] == "RUL_PDF_BROKEN"
    _, limited = await session_with(pdfs.make(pdfs.BOOK, no_copy=True))
    r = await post(st, [upload(limited)])
    assert r.status_code == 422 and r.json()["code"] == "RUL_BUILD_COPY"
    assert await count(RuleSource) == 0 and await count(AgtJob) == 0
    job = await job_of(await post(st, [upload(limited)], copy_ok=True))
    assert job.status == "DONE"
    async with UnitOfWork() as s:
        log = await s.scalar(select(AuditLog).where(AuditLog.action == "rul.build.start"))
        assert log.after["copy_authorized"] is True and len(log.after["copy_limited"]) == 1


async def test_link_only_source_refused(st: Setup):
    sid = new_id()
    async with UnitOfWork() as s:
        s.add(
            RuleSource(
                id=sid,
                store_id=st.kb.store_id,
                title_id=st.kb.title_id,
                url="https://example.com/a.pdf",
                kind="RULEBOOK",
                level="A",
                name="链接",
                publisher="x",
                language="中文",
                basis="x",
                license="x",
                created_by=MANAGER.staff_id,
                created_at=st.kb.created_at,
            )
        )
    r = await post(st, [{"source_id": str(sid)}])
    assert r.json()["code"] == "RUL_BUILD_NO_FILE", r.text


async def test_lesson_failure_keeps_build(st: Setup, monkeypatch):
    """S24b-AC-08：讲解起草不出来，规则库照样建好，只是没有讲解。"""
    real = mock_build.reply

    def script(system: str, user: str) -> Any:
        if '{"steps":[' in user:
            raise LlmError("SERVICE", billable=False)
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", script)
    job = await built(st)
    assert (job.status, job.error) == ("DONE", None)
    assert job.result["lesson"] == 0


async def test_retry_reuses_paid_calls(st: Setup):
    """AC-07：出题那步一直失败，任务停下；重试时做过的步骤不再调用模型。"""
    seen: list[str] = []
    broken = True

    real = mock_build.reply

    def script(system: str, user: str) -> Any:
        seen.append(user[:40])
        if broken and '{"tests":[' in user:
            raise LlmError("SERVICE", billable=False)
        return real(system, user)

    mock_build.reply = script
    try:
        job = await built(st)
        assert (job.status, job.error) == ("FAILED", "MODEL")
        assert await count(RuleKb) == 1  # 没有写出半份草稿
        before = len([x for x in seen if x.startswith("任务：整理这款桌游的易错点")])
        assert before == 1
        broken = False
        seen.clear()
        async with client(MANAGER) as c:
            r = await c.post(f"/api/v1/agt/wb/jobs/{job.id}/retry")
        assert r.status_code < 300, r.text
        await jobs.join_all()
    finally:
        mock_build.reply = real
    assert not any(x.startswith(("任务：整理", "任务：找出")) for x in seen)
    async with UnitOfWork() as s:
        done = await s.get(AgtJob, job.id)
        assert done.status == "DONE", done.error


async def test_cost_cap_stops_build(st: Setup):
    """AC-08：算上预留会超过上限就停下，已花的照实结算。"""
    await configure(build_max_micro=400_000)
    job = await built(st)
    assert (job.status, job.error) == ("FAILED", "BUDGET")
    async with UnitOfWork() as s:
        spent = await s.scalar(select(RuleBuild.cost_micro))
        held = await s.scalar(
            select(func.sum(RuleBuildCall.reserved_micro)).where(RuleBuildCall.reply.is_(None))
        )
        kept = await s.scalar(
            select(func.count()).select_from(RuleBuildCall).where(RuleBuildCall.reply.is_not(None))
        )
    assert 0 < spent <= 400_000 and not held and kept


async def test_interrupted_call_is_settled_at_reserved(st: Setup):
    """进程中断留下的调用没有结果：重做前按预留值结算。"""
    bid = new_id()
    ref = new_id()
    async with UnitOfWork() as s:
        conf = await rul_settings(s)
        s.add(
            RuleBuild(
                id=bid,
                store_id=st.kb.store_id,
                kind="BUILD",
                title_id=st.kb.title_id,
                edition_id=st.edition.id,
                source_ids=[],
                created_by=MANAGER.staff_id,
                created_at=st.kb.created_at,
            )
        )
        await s.flush()
        await ledger().reserve(s, MANAGER, ref_id=ref, amount=700, day=st.kb.created_at.date())
        s.add(
            RuleBuildCall(
                build_id=bid,
                key="k" * 64,
                ref_id=ref,
                reserved_micro=700,
                created_at=st.kb.created_at,
            )
        )
        price = await build.get_price(s)
    m = build._Meter(bid, MANAGER, price, conf.build_max_micro)
    again = await m._begin("k" * 64, 500)
    assert isinstance(again, uuid.UUID) and again != ref
    async with UnitOfWork() as s:
        assert (await s.get(RuleBuild, bid)).cost_micro == 700
    await m._end("k" * 64, again, 20, "{}")
    assert await m._begin("k" * 64, 500) == "{}"
    async with UnitOfWork() as s:
        assert (await s.get(RuleBuild, bid)).cost_micro == 720


async def test_change_during_test_discards_result(st: Setup):
    """测试答题期间草稿又改了：结果作废，不算测过。"""
    job = await built(st)
    kb_id = uuid.UUID(job.result["kb_id"])
    real = mock_build.reply
    changed = False

    async def bump() -> None:
        nonlocal changed
        if not changed:
            changed = True
            async with UnitOfWork() as s:
                await s.execute(
                    update(RuleKb).where(RuleKb.id == kb_id).values(revision=RuleKb.revision + 1)
                )

    mock.on_call = bump
    async with client(MANAGER) as c:
        r = await c.post(
            "/api/v1/agt/wb/rule-tests",
            json={"kb_id": str(kb_id)},
            headers={"Idempotency-Key": "t1"},
        )
    again = await job_of(r)
    assert (again.status, again.error) == ("FAILED", "CHANGED")
    assert mock_build.reply is real


# ---------- 程序核对（纯函数）----------


def pages(*texts: str) -> list[drafting.Page]:
    return [drafting.Page(i, t) for i, t in enumerate(texts, start=1)]


def test_pdf_text_joins_broken_words():
    assert pdf._clean("sup\x02plies cor\ufffe\nner\r\nend") == "supplies corner\nend"


def test_split_page_without_any_cut():
    """模型没给出切分点的页：开头就没有时整页一节，中间没有时接在上一节后面。"""
    text = [drafting.Page(n, f"Page {n} " + "word " * 80) for n in (1, 2, 3)]
    assert [s.page for s in drafting.split("D1", text[:1], {"sections": []}, 1)] == [1]
    reply = {"sections": [{"page": 1, "title": "Goal", "start": "Page 1 word word"}]}
    out = drafting.split("D1", text, reply, 1)
    plain = "".join("".join(s.text.split()) for s in out)
    assert plain == "".join("".join(p.text.split()) for p in text)


def test_split_keeps_every_character():
    """AC-04：切开的都是原文；找不到的开头丢掉；页首续文并进上一节。"""
    text = pages(
        "序言文字在最前面。\n目标 先到 5 分的玩家获胜。", "接着上一页的话。\n风暴 所有船后退四格。"
    )
    reply = {
        "sections": [
            {"page": 1, "title": "目标", "start": "目标 先到 5 分的"},
            {"page": 1, "title": "编的", "start": "原文里没有这一句话"},
            {"page": 2, "title": "风暴", "start": "风暴所有船后退"},
        ],
        "groups": [{"title": "合起来", "members": [0, 2]}],
    }
    out = drafting.split("D1", text, reply, 1)
    assert [(s.code, s.title) for s in out] == [
        ("S001", "第 1 页"),
        ("S002", "目标"),
        ("S003", "风暴"),
        ("S004", "合起来"),
    ]
    assert out[1].text.endswith("接着上一页的话。")
    assert out[3].covers == ["S002", "S003"]
    plain = "".join("".join(s.text.split()) for s in out[:3])
    assert plain == "".join("".join(p.text.split()) for p in text)


def _home() -> dict[str, drafting.Section]:
    return {"S001": drafting.Section("S001", "D1", 1, "停靠费", "停靠时支付 2 枚金币给码头主人。")}


@pytest.mark.parametrize(
    ("text", "quote", "ok"),
    [
        ("停靠别人的码头付 2 枚金币", "支付 2 枚金币给码头主人", True),
        ("停靠别人的码头付 3 枚金币", "支付 2 枚金币给码头主人", False),
        ("停靠别人的码头付 2 枚金币", "支付金币的规则在别处写着", False),
    ],
)
def test_pitfall_needs_quote_and_numbers(text: str, quote: str, ok: bool):
    """AC-04：引文不在原文、数字对不上的补丁卡不采用，等店员确认。"""
    reply = {"patches": [{"text": text, "section": "S001", "quote": quote}]}
    (p,) = drafting.pitfalls(reply, _home(), "规则书")
    assert p.ok is ok


def test_notes_level_and_supersedes():
    by_code = _home() | {
        "S101": drafting.Section("S101", "D2", 1, "勘误", "停靠费应为 3 枚金币，不是 2 枚金币。")
    }
    row = {
        "text": "停靠费改为 3 枚金币",
        "source": "S101",
        "quote": "停靠费应为 3 枚金币",
        "sections": ["S001"],
        "replaces": {"section": "S001", "text": "支付 2 枚金币"},
    }
    (p,) = drafting.notes({"patches": [row]}, by_code, "勘误", "ERRATA", "A")
    assert p.ok and p.supersedes == [{"section": "S001", "text": "支付 2 枚金币"}]
    (b,) = drafting.notes({"patches": [row]}, by_code, "回复", "FAQ", "B")
    assert not b.ok
    row["replaces"] = {"section": "S001", "text": "原文没有的话"}
    (c,) = drafting.notes({"patches": [row]}, by_code, "勘误", "ERRATA", "A")
    assert not c.ok and c.supersedes == []


def test_verdicts_and_tests_are_strict():
    got = {"results": [{"n": 1, "ok": True}, {"n": 2, "ok": "true"}, {"n": 3, "ok": True}]}
    assert drafting.verdicts(got, 4) == [True, False, True, False]
    reply = {
        "tests": [
            {"question": "风暴退几格？", "expect": "4 格", "refs": ["S001", "S9"]},
            {"question": "风暴退几格", "expect": "重复", "refs": ["S001"]},
            {"question": "没有依据的题", "expect": "x", "refs": ["S9"]},
        ]
    }
    (t,) = drafting.tests(reply, "NORMAL", {"S001"}, set())
    assert t.refs == ["S001"]


def test_grade_by_rule():
    """AC-09：没写到的题给出答案就是编造；出错算 BROKEN；一次都没找到算没答对。"""
    yes, no, err = ({"reason": x} for x in ("ANSWERED", "NOT_IN_RULES", "ERROR"))
    assert build._by_rule("NONE", [no, no, no])[0] == "RIGHT"
    assert build._by_rule("NONE", [no, yes, no])[0] == "WRONG"
    assert build._by_rule("NORMAL", [no, no, no])[0] == "MISS"
    assert build._by_rule("NORMAL", [yes, err, yes])[0] == "BROKEN"
    assert build._by_rule("PITFALL", [yes, no, yes]) is None


# ---------- 文字识别适配器 ----------


async def test_deepseek_ocr(monkeypatch):
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "k")
    reply: dict[str, Any] = {
        "pages": [
            {"index": 1, "text": "second", "finish_reason": "length"},
            {
                "index": 0,
                "text": "<｜ref｜>Goal<｜/ref｜><｜box｜>[[1,2,3,4]]<｜/box｜>\nFirst wins",
                "finish_reason": "stop",
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer k"
        assert b"rich_layout_recognition" in request.read()
        return httpx.Response(200, json=reply)

    api = ocr.DeepSeekOcr(httpx.MockTransport(handler))
    out = await api.read(b"%PDF", 2)
    assert out == [ocr.OcrPage("Goal\nFirst wins", False), ocr.OcrPage("second", True)]
    with pytest.raises(ocr.OcrError) as e:
        await api.read(b"%PDF", 3)  # 少了一页
    assert e.value.billable
    reply = {"error": {"message": "x"}}
    with pytest.raises(ocr.OcrError) as e:
        await api.read(b"%PDF", 2)
    assert not e.value.billable


async def test_none_questions_answered_by_book_are_dropped():
    """ "没写到"的题要另外核对，资料里其实写了的不能留下。"""

    class Fake:
        asked = 0

        async def draft(self, book: str, user: str, key: str, effort: str = "") -> Any:
            if user.startswith(compose.ABSENT):
                n = user.count("题：")
                return {"results": [{"n": i, "ok": i != 1} for i in range(1, n + 1)]}
            self.asked += 1
            return {
                "tests": [
                    {"question": f"第{self.asked}批问题{i}", "expect": "答案", "refs": ["S001"]}
                    for i in range(30)
                ]
            }

    got = await build._make_tests(Fake(), "资料", "", {"S001"}, {})  # type: ignore[arg-type]
    none = [t.question for t in got if t.kind == "NONE"]
    assert len(none) == build.WANTED["NONE"] and "第3批问题0" not in none
