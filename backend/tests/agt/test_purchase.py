"""S27e 采购录入（验收用例 S27e-AC-01~11）。只用模拟模型和模拟集石，不联网。"""

import io
import json
import uuid
import zipfile
from datetime import date
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.agt.service import sheets, tools
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.models import Asset, GameCopy, GameEdition, GameTitle
from app.gam.schemas import CopyIn, CopyPurchaseIn, EditionIn
from app.gam.service import catalog, copies
from app.plt.models import AuditLog
from tests.agt.test_workbench import ask, call, card_entries, confirm, entries, new_session
from tests.gam.helpers import CLERK, MANAGER, title_in
from tests.plt.helpers import client
from tests.rul.helpers import setup

URL = "/api/v1/gam/purchase-orders"
FACTS = {"min_players": 2, "max_players": 4, "duration_min": 60, "difficulty": 2}
ZH = {"name": "中文版", "language": "中文"}


@pytest.fixture(autouse=True)
async def _world(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "game_lookup_provider", "mock")
    monkeypatch.setattr(get_settings(), "agt_file_dir", str(tmp_path))
    agent.reset()
    await setup()
    yield
    agent.reset()


async def add(
    name: str, *editions: tuple[str, str], **kw: Any
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    async with UnitOfWork() as s:
        t = await catalog.create_title(s, title_in(name, **kw), actor=MANAGER)
        ids = [
            (
                await catalog.create_edition(
                    s, EditionIn(title_id=t.id, name=n, language=lang), actor=MANAGER
                )
            ).id
            for n, lang in editions
        ]
    return t.id, ids


async def card(items: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    sid = await new_session()
    agent.script = [ToolCall("c1", "propose_purchase", {"items": items, **kw}), "已出卡片"]
    await ask(sid, "把这单入库")
    [c] = await card_entries(sid)
    assert c["action"] == "PURCHASE"
    return c


async def post(body: dict[str, Any], key: str, by: Any = MANAGER) -> Any:
    async with client(by) as c:
        return await c.post(
            URL, json=body, headers={"Idempotency-Key": key, "X-Request-ID": f"agtcard-{key}"}
        )


async def count(model: Any) -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(model)) or 0


async def test_exact_match_ignores_case_and_punctuation():
    """AC-01：大小写、全角、标点不同也算同名；默认选已有版本，不提供新建作品。"""
    _, [ed] = await add("Azul：花砖物语", ("中文版", "中文"))
    c = await card([{"name": "ＡＺＵＬ 花砖物语", "count": 2, "unit_price": "¥1,128.50"}])
    [line] = c["display"]["lines"]
    assert [x["kind"] for x in line["choices"]] == ["EDITION", "NEW_EDITION"]
    assert line["pick"] == 0 and line["choices"][0]["edition_id"] == str(ed)
    assert line["unit_price_fen"] == 112850


async def test_edition_choice():
    """版本：写明且只对上一个就选它；对不上就新建版本；没写明且有多个时由店长选。"""
    await add("山屋惊魂", ("中文版", "简体中文"), ("英文版", "英文"))
    c = await card(
        [
            {"name": "山屋惊魂", "language": "中文"},
            {"name": "山屋惊魂", "language": "德文"},
            {"name": "山屋惊魂"},
            {"name": "山屋惊魂", "edition": "基础版", "language": "中文"},
        ]
    )
    a, b, d, e = c["display"]["lines"]
    assert e["pick"] is None  # 语言相同、版本名对不上：很可能是同一版，由店长选
    assert a["choices"][a["pick"]]["edition"] == "中文版"
    assert b["choices"][b["pick"]]["kind"] == "NEW_EDITION"
    assert b["edition"]["name"] == "德文版"
    assert d["pick"] is None


async def test_similar_names_not_preselected():
    """AC-02：只有相近的名称时列出候选，不预选；未上架的作品也查得到。"""
    await add("璀璨宝石：对决", ("中文版", "中文"), listed=False)
    c = await card([{"name": "璀璨宝石"}])
    [line] = c["display"]["lines"]
    assert line["pick"] is None
    assert [x["kind"] for x in line["choices"]] == ["EDITION", "NEW_EDITION", "NEW_TITLE"]


async def test_new_title_from_gstone_or_blank():
    """AC-03、04：有集石链接带出必填项；没有链接就留空，不猜；链接读不到时有提示。"""
    c = await card(
        [
            {"name": "新游甲", "gstone_link": "12345"},
            {"name": "完全不同的乙"},
            {"name": "另外一款丙", "gstone_link": "404"},
        ]
    )
    a, b, d = c["display"]["lines"]
    assert a["title"]["name"] == "示例桌游" and a["title"]["min_players"] == 2
    assert a["title"]["cover_url"] and a["edition"]["publisher"] == "示例出版社"
    for x in (b, d):
        assert x["choices"][x["pick"]]["kind"] == "NEW_TITLE"
        assert x["title"]["min_players"] is None and x["title"]["difficulty"] is None
    assert d["notes"] == ["GSTONE_FAILED"]


async def test_gstone_name_is_checked_too():
    """集石的正式名称和库里的一样时，算已有作品。"""
    await add("示例桌游", ("中文版", "中文"))
    c = await card([{"name": "店铺里的别的叫法", "gstone_link": "12345"}])
    [line] = c["display"]["lines"]
    assert line["choices"][line["pick"]]["title"] == "示例桌游"


async def test_order_all_kinds():
    """AC-05、07：已有版本、新版本、新作品、新扩展一起入库；重放不重复；审计能看出来自助手。"""
    tid, [ed] = await add("卡卡颂", ("中文版", "中文"))
    c = await card([{"name": "卡卡颂", "count": 2, "unit_price": "100"}])
    r = await confirm(c["card_id"])
    assert r.status_code == 200 and r.json()["action"] == "PURCHASE"
    body = {
        "purchased_on": "2026-12-20",
        "purchase_channel": "ONLINE",
        "lines": [
            {"edition_id": str(ed), "count": 2, "unit_price_fen": 10000},
            {
                "title_id": str(tid),
                "edition": {"name": "英文版", "language": "英文"},
                "count": 1,
            },
            # 扩展写在基础作品前面也行
            {
                "title": {"name": "新游：扩展", "base_name": "新游", **FACTS},
                "edition": ZH,
                "count": 1,
                "unit_price_fen": 5050,
            },
            {"title": {"name": "新游", **FACTS}, "edition": ZH, "count": 1, "unit_price_fen": 9900},
            # 同一款新作品的第二行：不再新建作品和版本
            {"title": {"name": "新 游", **FACTS}, "edition": ZH, "count": 1, "unit_price_fen": 1},
        ],
    }
    r = await post(body, c["card_id"])
    assert r.status_code == 201, r.text
    out = r.json()
    assert (out["titles_created"], out["editions_created"]) == (2, 3)
    assert len(out["copies"]) == 6 and out["total_fen"] == 34951
    async with UnitOfWork() as s:
        rows = {
            code: cp
            for cp, code in await s.execute(
                select(GameCopy, Asset.code).join(Asset, Asset.id == GameCopy.asset_id)
            )
        }
        got = [rows[x] for x in out["copies"]]
        assert [x.purchase_price_fen for x in got] == [10000, 10000, None, 5050, 9900, 1]
        assert {(x.purchased_on, x.purchase_channel) for x in got} == {
            (date(2026, 12, 20), "ONLINE")
        }
        exp = await s.scalar(select(GameTitle).where(GameTitle.name == "新游：扩展"))
        base = await s.scalar(select(GameTitle).where(GameTitle.name == "新游"))
        assert exp and base and exp.kind == "EXPANSION" and exp.base_title_id == base.id
        logs = set(
            await s.scalars(
                select(AuditLog.action).where(AuditLog.request_id == f"agtcard-{c['card_id']}")
            )
        )
        assert {
            "gam.title.create",
            "gam.edition.create",
            "gam.copy.create",
            "gam.copy.purchase",
        } <= logs
    n = await count(GameCopy)
    again = await post(body, c["card_id"])
    assert again.status_code == 201 and again.json() == out
    assert await count(GameCopy) == n


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        ({"title": {"name": "卡卡颂！", **FACTS}, "edition": ZH, "count": 1}, "GAM_TITLE_EXISTS"),
        (
            {"title": {"name": "扩", "base_name": "没有的", **FACTS}, "edition": ZH, "count": 1},
            "GAM_BASE_NOT_FOUND",
        ),
        ({"edition_id": str(uuid.uuid4()), "count": 1}, "GAM_EDITION_NOT_FOUND"),
    ],
)
async def test_one_bad_line_rolls_back_everything(bad: dict[str, Any], code: str):
    """AC-06：任何一行失败，整单不入库，指出第几行；改好后用同一编号可以再提交。"""
    await add("卡卡颂", ("中文版", "中文"))
    before = [await count(m) for m in (GameTitle, GameEdition, GameCopy)]
    good = {"title": {"name": "好的一行", **FACTS}, "edition": ZH, "count": 3}
    r = await post({"lines": [good, bad]}, "k1")
    assert r.json()["code"] == code and r.json()["details"]["line"] == 2
    assert r.json()["message"].startswith("第 2 行：")
    assert [await count(m) for m in (GameTitle, GameEdition, GameCopy)] == before
    assert (await post({"lines": [good]}, "k1")).status_code == 201


async def test_report_after_retry():
    """失败后在同一张卡片上再试成功：最后的结果是成功，成功后不再被改。"""
    c = await card([{"name": "没有的作品"}])
    await confirm(c["card_id"])
    async with client(MANAGER) as h:
        for ok in (False, True, False):
            await h.post(f"/api/v1/agt/cards/{c['card_id']}/result", json={"ok": ok, "code": "X"})
    from app.agt.models import AgtCard

    async with UnitOfWork() as s:
        row = await s.get(AgtCard, uuid.UUID(c["card_id"]))
        assert row is not None and row.result == "OK"


async def test_order_validation():
    before = await count(GameCopy)
    ok = {"title": {"name": "甲", **FACTS}, "edition": ZH, "count": 1}
    for body in (
        {"lines": []},
        {"lines": [{"count": 1}]},
        {"lines": [{**ok, "edition_id": str(uuid.uuid4())}]},
        {"lines": [{"title": ok["title"], "count": 1}]},
        {"lines": [{**ok, "count": 50}] * 5},  # 250 盒
        {"lines": [{**ok, "unit_price_fen": -1}]},
    ):
        assert (await post(body, str(uuid.uuid4()))).status_code == 422
    r = await post({"lines": [ok], "purchase_channel": "NOPE"}, "k2")
    assert r.status_code in (400, 409, 422)
    assert await count(GameCopy) == before


async def test_permissions():
    """AC-10：没有桌游管理权限，工具不提供，接口也拒绝。"""
    r = await post({"lines": [{"edition_id": str(uuid.uuid4()), "count": 1}]}, "k3", by=CLERK)
    assert r.status_code == 403
    helper = CLERK.__class__(
        actor_type="USER",
        actor_id="helper",
        staff_id=uuid.uuid4(),
        role_code="staff",
        permissions=(CLERK.permissions | {"agt.workbench"}) - {"gam.catalog.manage"},
    )
    sid = await new_session(helper)
    agent.script = [ToolCall("c1", "propose_purchase", {"items": [{"name": "甲"}]}), "好"]
    await ask(sid, "入库", by=helper)
    assert "propose_purchase" not in {t.name for t in agent.calls[0][2]}
    assert not [e for e in await entries(sid, helper) if e["kind"] == "CARD"]


async def test_hints():
    """AC-11：同一天已有库存、合计对不上、单价认不出，都有提示。"""
    _, [ed] = await add("卡卡颂", ("中文版", "中文"))
    async with UnitOfWork() as s:
        [cp] = await copies.create_copies(s, CopyIn(edition_id=ed), actor=MANAGER)
        await gam.set_purchase(
            s, CopyPurchaseIn(copy_ids=[cp.id], purchased_on=date(2026, 12, 1)), actor=MANAGER
        )
    c = await card(
        [
            {"name": "卡卡颂", "unit_price": "88"},
            {"name": "没有的作品", "unit_price": "面议"},
        ],
        purchased_on="2026-12-01",
        channel="网店",
        total="100 元",
    )
    d = c["display"]
    assert [x["notes"] for x in d["lines"]] == [["SAME_DAY"], ["BAD_PRICE"]]
    assert d["stated_total_fen"] == 10000 and d["purchase_channel"] == "ONLINE"
    seen = json.dumps(str(agent.calls[-1][1]), ensure_ascii=False)
    assert "total_mismatch" in seen and "可能录过" in seen


def test_to_fen():
    assert [tools.wbtools.purchase.to_fen(x) for x in ("128", "￥1,280.5元", "0", "33.335")] == [
        12800,
        128050,
        0,
        3334,
    ]
    assert [
        tools.wbtools.purchase.to_fen(x)
        for x in (None, "", "-5", "NaN", "Infinity", "1e30", "面议")
    ] == [None] * 7


# ---------- 读表格 ----------


def xlsx(rows: list[list[Any]]) -> bytes:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SHEET = [
    ["收货地址", "某市某路 1 号", None, None],
    ["商品", "数量", "单价", "收件人", "联系电话"],
    ["卡坦岛", 2, 128.5, "张三", 13800001111],
    ["璀璨宝石", 1, 99, "张三", "138 0000 1111"],
    ["备注：打 13900002222", None, None, None, None],
]


async def read(name: str, data: bytes, **args: Any) -> str:
    sid = await new_session()
    async with client(MANAGER) as c:
        r = await c.post(
            f"/api/v1/agt/wb/sessions/{sid}/files", params={"name": name}, content=data
        )
        assert r.status_code == 201, r.text
    agent.script = [ToolCall("c1", "read_file", {"name": name, **args}), "好"]
    await ask(sid, "读一下")
    [step] = [e for e in await entries(sid) if e["kind"] == "STEP"]
    return step["data"]["shown"]


@pytest.mark.parametrize("kind", ["xlsx", "csv", "gbk"])
async def test_read_sheet_hides_personal(kind: str):
    """AC-08：读到商品行；收货人、电话、地址不交给模型。"""
    if kind == "xlsx":
        got = await read("采购.xlsx", xlsx(SHEET))
    else:
        text = "\n".join(",".join("" if v is None else str(v) for v in r) for r in SHEET)
        got = await read("采购.csv", text.encode("gb18030" if kind == "gbk" else "utf-8-sig"))
    assert "卡坦岛 | 2 | 128.5" in got and "璀璨宝石 | 1 | 99" in got
    for secret in ("张三", "1380000", "138 0000", "某路", "1390000"):
        assert secret not in got


async def test_read_pages():
    got = json.loads(await read("长.csv", "\n".join(f"作品{i},1" for i in range(200)).encode()))
    assert len(got["rows"]) == 150 and got["next_row"] == 151


async def test_unreadable(monkeypatch):
    """AC-09：图片、PDF、损坏、解压过大、带 XML 实体的 xlsx 都读不了，会话照常。"""
    assert "UNSUPPORTED" in await read("单.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    assert "UNSUPPORTED" in await read("单.pdf", b"%PDF-1.7\n")
    assert "UNREADABLE" in await read("坏.xlsx", b"PK\x03\x04" + b"0" * 50)
    src = zipfile.ZipFile(io.BytesIO(xlsx(SHEET)))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in src.infolist():
            data = src.read(i)
            if i.filename == "xl/workbook.xml":
                data = b'<!DOCTYPE x [<!ENTITY a "aaaa">]>' + data
            z.writestr(i.filename, data)
    assert "UNREADABLE" in await read("实体.xlsx", buf.getvalue())
    monkeypatch.setattr(sheets, "MAX_UNPACKED", 100)
    assert "太大" in await read("大.xlsx", xlsx(SHEET))


async def test_files_of_other_sessions_not_readable():
    await read("甲.csv", b"a,1\n")
    sid = await new_session()
    agent.script = [ToolCall("c1", "read_file", {"name": "甲.csv"}), "好"]
    await ask(sid, "读一下")
    [step] = [e for e in await entries(sid) if e["kind"] == "STEP"]
    assert step["data"]["error"] == "NOT_FOUND"


async def test_api_requires_key():
    r = await call(MANAGER, "GET", "/sessions")
    assert r.status_code == 200
    async with client(MANAGER) as c:
        r = await c.post(URL, json={"lines": [{"edition_id": str(uuid.uuid4()), "count": 1}]})
    assert r.status_code == 400
