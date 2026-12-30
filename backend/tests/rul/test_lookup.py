"""S53 规则速查：按名称查讲解、说明和规则书条目（S53-AC-01~05、07）。只用自编规则。"""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.rul.models import QaMessage, RuleSection
from app.rul.service import limits, lookup
from app.rul.service.retrieval import Doc
from tests.gam.helpers import CLERK, make_copy
from tests.rul.helpers import Setup, configure, draft, setup
from tests.rul.test_lesson import ROLES, STEPS, add, cost_rows, ids, unconfirm, unit
from tests.rul.test_library import call
from tests.rul.test_whole import with_expansions
from tests.ses.helpers import customer

GROUPS = [(("反转牌", "转向牌", "Reverse"), "反转牌"), (("跳过牌", "skip"), "跳过牌")]


def test_words():
    assert lookup.words("REVERSE", GROUPS)[:2] == ["reverse", "反转牌"]
    assert "转向牌" in lookup.words("反转", GROUPS)  # 只输入一部分
    assert lookup.words("牌", GROUPS) == ["牌"]  # 一个字不展开
    assert lookup.words("反转牌", GROUPS).count("反转牌") == 1
    assert lookup.words("，。！", GROUPS) == []


def test_rank_and_snippet():
    assert lookup.rank("男爵", "", ["男爵"]) == 0
    assert lookup.rank("男爵（3）", "", ["男爵"]) == 1
    assert lookup.rank("各张牌", "打出{男爵}时比较手牌", ["男爵"]) == 2
    assert lookup.rank("各张牌", "公主", ["男爵"]) is None
    text = "▦ 男爵 公主\n· 公主：弃掉就出局\n· {男爵}：和一名玩家比较手牌"
    assert lookup.snippet(text, ["男爵"]) == "· 男爵：和一名玩家比较手牌"
    long = lookup.snippet("甲" * 60 + "男爵" + "乙" * 60, ["男爵"])
    assert "男爵" in long and long.startswith("…") and long.endswith("…")


def test_sections_only_by_title():
    docs = [
        Doc("A", "书第 1 页", "风暴牌：巨浪", "后退 4 格"),
        Doc("B", "书第 2 页", "风暴", "所有船"),
        Doc("C", "书第 3 页", "装货", "风暴时不能装"),
        Doc("P", "勘误", "风暴", "风暴", is_patch=True, kind="FAQ"),
    ]
    assert [d.code for d in lookup.find_sections(docs, ["风暴"])] == ["B", "A"]
    assert lookup.find_sections(docs, ["风"]) == []
    er = [Doc("E", "书第 4 页", "Lighthouse Keeper", "x")]
    assert lookup.find_sections(er, ["er"]) == []
    assert lookup.find_sections(er, ["keeper"]) == er
    # 译名里的一个字也不拿来查
    assert lookup.find_sections(docs, ["storm", "风"]) == []


@pytest.fixture
async def st() -> Setup:
    limits.reset()
    out = await setup()
    yield out
    limits.reset()


async def look(st: Setup, q: str, by: Any = None, **body: Any) -> Any:
    data = {"players": 2, "q": q} | body
    return await call("POST", f"/lookup/{st.edition.id}", data, by=by or st.alice)


async def found(st: Setup, q: str, by: Any = None, **body: Any) -> Any:
    r = await look(st, q, by, **body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_lookup(st: Setup):
    """AC-01、02、03、07。"""
    of = ids(await add(st.kb.id))
    before = await cost_rows()
    got = await found(st, "停靠费")
    assert not got["need_players"] and not got["more"]
    assert [x["title"] for x in got["units"]] == ["停靠费"]
    [e] = got["entries"]
    assert e["label"] == "规则书第 3 页" and e["origin"] == "ORIGINAL" and e["original"] is None
    assert "支付 2 枚金币" in "".join(s["text"] for s in e["segments"])
    assert [n["kind"] for n in e["notes"]] == ["ERRATA"]
    assert got["notes"] == []  # 勘误已附在条目里
    assert await found(st, "买路钱") == got  # 俗称

    # 正文里的词：查得到讲解，查不到规则书条目
    got = await found(st, "金币")
    assert [x["title"] for x in got["units"]] == ["停靠费"] and got["entries"] == []
    assert [n["kind"] for n in got["notes"]] == ["ERRATA"]
    # 标题对上的在前
    assert [x["title"] for x in (await found(st, "目标"))["units"]][0] == "目标"
    # 待核对的说明不给看
    assert (await found(st, "还没有核对"))["notes"] == []

    # 人数不适用、没确认的不出现
    assert [x["title"] for x in (await found(st, "布置"))["units"]] == ["两人布置"]
    assert [x["title"] for x in (await found(st, "布置", players=3))["units"]] == ["多人布置"]
    await unconfirm(of["停靠费"])
    assert (await found(st, "停靠费"))["units"] == []

    assert await cost_rows() == before
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(QaMessage)) == 0


async def test_other_roles(st: Setup):
    """AC-02：没定角色也能查别人的角色，并能带上角色打开。"""
    assert (await call("PUT", f"/kbs/{st.kb.id}/roles", {"roles": ROLES})).status_code == 200
    owl = {
        "kind": "ROLE",
        "stage": "ROLE",
        "title": "玩猫头鹰",
        "text": "能看远处。",
        "refs": ["S02"],
        "when": {"roles": ["OWL"]},
    }
    await add(st.kb.id, [*STEPS, owl])
    for role in (None, "CAT"):
        [x] = (await found(st, "猫头鹰", role=role))["units"]
        assert (x["role"], x["role_names"]) == ("OWL", ["猫头鹰"])
        assert (await unit(st, x["id"], role=x["role"])).status_code == 200


async def test_expansions(st: Setup):
    """AC-02：没用的扩展的讲解和角色不出现；几个角色共用的单元，带上本桌用得到的那个才能打开。"""
    kb = await with_expansions(st, ("风暴海扩展", None))
    roles = [ROLES[1] | {"ext": "E0"}, ROLES[0]]
    r = await call("PUT", f"/kbs/{kb.id}/roles", {"roles": roles})
    assert r.status_code == 200, r.text
    turn = {"kind": "TURN", "refs": ["S02"]}
    await add(
        kb.id,
        [
            *STEPS,
            turn | {"title": "巨浪", "text": "巨浪来了。", "when": {"exts": ["E0"]}},
            turn
            | {
                "kind": "ROLE",
                "stage": "ROLE",
                "title": "夜航",
                "text": "两个角色都会。",
                "when": {"roles": ["OWL", "CAT"]},
            },
        ],
    )
    assert (await found(st, "巨浪", exts=[]))["units"] == []
    assert len((await found(st, "巨浪", exts=["E0"]))["units"]) == 1
    [x] = (await found(st, "夜航", exts=[]))["units"]
    assert (x["role"], x["role_names"]) == ("CAT", ["猫船长"])
    assert (await unit(st, x["id"], role=x["role"], exts=[])).status_code == 200


async def test_limits(st: Setup):
    """AC-04：不能借查询翻看整本。"""
    async with UnitOfWork() as s:
        s.add_all(
            RuleSection(
                id=new_id(),
                kb_id=st.kb.id,
                code=f"X{i}",
                doc="book",
                page=1,
                title=f"货卡{i}",
                text="x",
            )
            for i in range(6)
        )
    got = await found(st, "货卡")
    assert len(got["entries"]) == lookup.ENTRIES_MAX and got["more"]
    assert (await found(st, "货"))["entries"] == []
    assert (await look(st, "  ")).status_code == 422
    empty = await found(st, "，。")
    assert not (empty["units"] or empty["notes"] or empty["entries"])


async def test_access(st: Setup):
    """AC-05。"""
    got = await found(st, "风暴", players=None)
    # 登记了 1 人、没有讲解：照样能查规则书条目，不提示选人数
    assert not got["need_players"] and len(got["entries"]) == 1
    # 店员没带桌位：人数未知，不查讲解
    got = await found(st, "风暴", CLERK, players=None)
    assert got["need_players"] and len(got["entries"]) == 1 and got["units"] == []
    r = await look(st, "风暴", await customer("bob"))
    assert (r.status_code, r.json()["code"]) == (403, "RUL_NOT_SEATED")
    r = await call("POST", f"/lookup/{uuid.uuid4()}", {"q": "风暴"}, by=st.alice)
    assert r.status_code == 404
    other = await make_copy(st.world, "只有草稿")
    await draft(other[1].code)
    r = await call("POST", f"/lookup/{other[1].id}", {"q": "风暴"}, by=st.alice)
    assert r.status_code == 404
    limits.reset()
    for _ in range(lookup.PER_MINUTE):
        await found(st, "风暴")
    assert (await look(st, "风暴")).status_code == 429
    assert (await look(st, "风暴", CLERK)).status_code == 200  # 各算各的
    limits.reset()
    await configure(enabled=False)
    assert (await look(st, "风暴")).status_code == 403
