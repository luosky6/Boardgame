"""S31 规则讲解：目录、单元、来历、提问带单元、起草和学完测试（S31-AC-01~16）。

只用自编规则和模拟模型。选单元的纯函数见 test_lesson_path.py。
"""

import base64
import uuid
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.agt.models import AgtCostLedger, AgtJob
from app.agt.service import jobs
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.plt.models import AuditLog, Outbox
from app.rul.adapters import mock_build
from app.rul.adapters.llm import mock
from app.rul.models import QaMessage, RuleBuild, RuleKb, RuleLessonStep, RuleLessonTest, RuleSection
from app.rul.schemas import LessonAt, LessonEdit, LessonFile, RuleAskIn
from app.rul.service import art as art_service
from app.rul.service import ask as service
from app.rul.service import build, compose, drafting, lesson, library
from app.rul.service import kb as kbs
from tests.gam.helpers import CLERK, MANAGER
from tests.plt.helpers import client
from tests.rul.helpers import STORM, Setup, ask, configure, kb_file, seat, setup
from tests.rul.test_library import call, review_all, tested
from tests.rul.test_whole import expansion, with_expansions
from tests.ses.helpers import advance, customer, register

# 顺序由店长定，不按种类排
STEPS: list[dict[str, Any]] = [
    {"kind": "GOAL", "title": "目标", "text": "先集齐 5 座灯塔。", "refs": ["S01"]},
    {
        "kind": "SETUP",
        "title": "两人布置",
        "text": "把船放好。",
        "refs": ["S02"],
        "when": {"max_players": 2},
    },
    {
        "kind": "SETUP",
        "title": "多人布置",
        "text": "每人放一艘船。",
        "refs": ["S02"],
        "when": {"min_players": 3},
    },
    {
        "kind": "TURN",
        "title": "装货",
        "text": "每回合最多装 3 箱。",
        "example": "已有 2 箱时，还能再装 1 箱。",
        "refs": ["S02", "S01"],
    },
    {"kind": "END", "title": "结束", "text": "弃到 6 张，补满市场。", "refs": ["S07"]},
    {
        "kind": "PITFALL",
        "stage": "LATER",
        "trigger": "停在别人的码头",
        "title": "停靠费",
        "text": "停靠费是 3 枚金币。",
        "refs": ["P01"],
    },
]
ROLES = [
    {"code": "CAT", "name": "猫船长", "trait": "装得多", "level": 1},
    {"code": "OWL", "name": "猫头鹰", "trait": "看得远", "level": 3},
]


@pytest.fixture
async def st() -> Setup:
    out = await setup()
    yield out
    await jobs.join_all()
    mock.reset()


async def add(kb_id: Any, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """直接走 service：每个 HTTP 请求要几百毫秒，接口本身另有用例。"""
    kid = uuid.UUID(str(kb_id))
    async with UnitOfWork() as s:
        for x in steps or STEPS:
            await lesson.save(s, kid, None, LessonEdit(**x), actor=MANAGER)
        await s.flush()
        return (await library.detail(s, kid)).model_dump(mode="json")


async def path(st: Setup, by: Any = None, **body: Any) -> Any:
    data = {"players": 2} | body
    r = await call("POST", f"/lessons/{st.edition.id}/path", data, by=by or st.alice)
    assert r.status_code == 200, r.text
    return r.json()


async def unit(st: Setup, unit_id: str, by: Any = None, **body: Any) -> Any:
    data = {"players": 2} | body
    return await call("POST", f"/lessons/{st.edition.id}/units/{unit_id}", data, by=by or st.alice)


def titles(got: dict[str, Any]) -> list[str]:
    return [x["title"] for x in got["units"]]


def ids(detail: dict[str, Any]) -> dict[str, str]:
    return {x["title"]: x["id"] for x in detail["lesson"]}


def body(x: dict[str, Any], **kw: Any) -> dict[str, Any]:
    keys = ("kind", "stage", "title", "trigger", "when", "text", "example", "refs")
    return {k: x[k] for k in keys} | kw


async def unconfirm(unit_id: str, note: str | None = None) -> None:
    async with UnitOfWork() as s:
        x = await s.get(RuleLessonStep, uuid.UUID(unit_id))
        x.confirmed_at, x.note = None, note


async def games(who: Principal) -> Any:
    async with UnitOfWork() as s:
        return (await kbs.list_games(s, who)).games[0]


async def cost_rows() -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(AgtCostLedger)) or 0


# ---------- 目录和单元 ----------


async def test_players_and_no_model(st: Setup):
    """AC-01、05：人数不同布置不同；开局前和用到再看的依次给出；不调用模型、没有费用。"""
    assert not (await games(st.alice)).has_lesson
    out = await add(st.kb.id)
    assert out["lesson_ready"] and (await games(st.alice)).has_lesson
    msg = await ask(st, "教我们玩吧")
    assert (msg.result, msg.suggest_ticket) == ("TEACH", "TEACH")

    two = await path(st)
    assert two["ready"] and (two["counts"], two["solo"]) == ([2, 3, 4], False)
    assert titles(two) == ["目标", "两人布置", "装货", "结束", "停靠费"]
    assert "多人布置" in titles(await path(st, players=4))
    assert "text" not in two["units"][0]  # 目录不含正文
    later = two["units"][-1]
    assert (later["stage"], later["trigger"]) == ("LATER", "停在别人的码头")

    got = (await unit(st, two["units"][2]["id"])).json()
    assert got["cites"] == ["规则书第 2 页", "规则书第 1 页"] and got["example"]
    assert (await unit(st, later["id"])).json()["cites"] == ["官方勘误第 1 页"]
    assert mock.calls == [] and await cost_rows() == 0


async def test_table_prefills_players(st: Setup):
    """人数按这张桌的登记预填；超出范围时说明支持的人数，不给目录。"""
    await add(st.kb.id)
    got = await path(st, players=None)
    assert (got["players"], got["ready"], got["units"]) == (1, False, [])
    await register(st.tables.ids["T001"], 1)
    got = await path(st, players=None)
    assert got["players"] == 2 and got["ready"]
    got = await path(st, players=9)
    assert (got["ready"], got["counts"]) == (False, [2, 3, 4])
    # 店员没有桌位时先选人数
    got = await path(st, CLERK, players=None)
    assert got["players"] is None and got["ready"] and got["units"] == []


async def test_access_and_conditions(st: Setup):
    """AC-09、16：没入桌 403；条件不符、没确认的 404；后端重新检查，不信目录。"""
    of = ids(await add(st.kb.id))
    r = await unit(st, of["目标"], await customer("bob"))
    assert (r.status_code, r.json()["code"]) == (403, "RUL_NOT_SEATED")
    assert (await unit(st, of["多人布置"])).status_code == 404
    assert (await unit(st, of["多人布置"], players=3)).status_code == 200
    assert (await unit(st, str(uuid.uuid4()))).status_code == 404
    # 用到再看的没确认：只停用这一项
    await unconfirm(of["停靠费"])
    got = await path(st)
    assert got["ready"] and [x["title"] for x in got["units"] if not x["available"]] == ["停靠费"]
    assert (await unit(st, of["停靠费"])).status_code == 404
    # 开局前的确认过又退回：只跳过这一段，正文也不给，列表上看得到几段待确认
    await unconfirm(of["两人布置"], "CHANGED")
    got = await path(st)
    off = {x["title"] for x in got["units"] if not x["available"]}
    assert got["ready"] and off == {"停靠费", "两人布置"}
    assert (await unit(st, of["两人布置"])).status_code == 404
    assert (await unit(st, of["目标"])).status_code == 200
    row = next(x for x in (await call("GET", "/kbs")).json() if x["id"] == str(st.kb.id))
    assert row["lesson_waiting"] == 2
    # 开局前的从没审过：这条路线不能用，其他人数不受影响
    await unconfirm(of["两人布置"])
    assert not (await path(st))["ready"] and (await path(st, players=3))["ready"]
    assert (await unit(st, of["目标"])).status_code == 404
    assert (await games(st.alice)).has_lesson
    async with UnitOfWork() as s:
        found = await kbs.for_title(s, (await games(st.alice)).title_id)
    assert found[0][1]  # 桌游详情的"初次教学"亮起
    await configure(enabled=False)
    assert (await unit(st, of["目标"], players=3)).status_code == 403


async def test_available_after_limits(st: Setup):
    """S24b-AC-05：次数用完后，普通问题不能问，"教我们玩"和讲解仍可用。"""
    await add(st.kb.id)
    await configure(per_table_day=1)
    await ask(st, "教我们玩")
    with pytest.raises(AppError) as e:
        await ask(st, "风暴后退几格")
    assert e.value.code == "RUL_TABLE_LIMIT"
    assert (await ask(st, "完整教一遍")).result == "TEACH" and (await path(st))["ready"]


async def test_roles(st: Setup):
    """AC-03、09：只看自己的角色；还没定时没有；换角色不影响其他单元；店员可以看全部。"""
    assert (
        await call("PUT", f"/kbs/{st.kb.id}/roles", {"roles": ROLES}, by=CLERK)
    ).status_code == 403
    r = await call("PUT", f"/kbs/{st.kb.id}/roles", {"roles": ROLES})
    assert r.status_code == 200, r.text
    of_role = [
        {
            "kind": "ROLE",
            "stage": "ROLE",
            "title": f"玩{x['name']}",
            "text": "多装货。",
            "refs": ["S02"],
            "when": {"roles": [x["code"]]},
        }
        for x in ROLES
    ]
    of = ids(await add(st.kb.id, [*STEPS, *of_role]))
    none = await path(st)
    assert [x["name"] for x in none["roles"]] == ["猫船长", "猫头鹰"]
    cat = await path(st, role="CAT")
    assert [x for x in titles(cat) if x not in titles(none)] == ["玩猫船长"]
    assert (await unit(st, of["玩猫头鹰"], role="CAT")).status_code == 404
    assert (await unit(st, of["玩猫头鹰"], role="OWL")).status_code == 200
    assert {"玩猫船长", "玩猫头鹰"} <= set(titles(await path(st, CLERK)))
    await unconfirm(of["玩猫船长"])
    cat = await path(st, role="CAT")
    assert cat["ready"] and [x["title"] for x in cat["units"] if not x["available"]] == ["玩猫船长"]
    check = (await call("GET", f"/kbs/{st.kb.id}/lesson-check")).json()
    assert check["roles_waiting"] == ["猫船长"]
    r = await call("POST", f"/kbs/{st.kb.id}/lesson-preview", {"players": 2, "role": "CAT"})
    assert r.json() == {"ready": True, "ids": [x["id"] for x in cat["units"]]}
    # 还有单元在用的角色不能删；单元不能用没登记的角色
    r = await call("PUT", f"/kbs/{st.kb.id}/roles", {"roles": ROLES[:1]})
    assert r.json()["code"] == "RUL_ROLE_USED"
    bad = of_role[0] | {"when": {"roles": ["DOG"]}}
    assert (await call("POST", f"/kbs/{st.kb.id}/lesson", bad)).status_code == 422


async def test_expansions(st: Setup):
    """AC-02、12：按桌上的扩展预填，可以改；替换的做法不会同时出现；没包含的扩展写明。"""
    storm = await expansion(st, "风暴海")
    await expansion(st, "冰海")
    kb = await with_expansions(st, ("风暴海扩展", storm.code))
    turn = {"kind": "TURN", "text": "装货。", "refs": ["S02"]}
    await add(
        kb.id,
        [
            {"kind": "GOAL", "title": "目标", "text": "集灯塔。", "refs": ["S01"]},
            {"kind": "SETUP", "title": "布置", "text": "放好船。", "refs": ["S02"]},
            turn | {"title": "基础回合", "when": {"not_exts": ["E0"]}},
            turn | {"title": "风暴回合", "when": {"exts": ["E0"]}},
            {
                "kind": "END",
                "title": "基础结束",
                "text": "补满市场。",
                "refs": ["S06"],
                "when": {"not_exts": ["E0"]},
            },
        ],
    )
    got = await path(st)
    assert [(x["key"], x["on"]) for x in got["exts"]] == [("E0", True)]
    assert got["missing_exts"] == ["冰海"] and not got["ready"]
    got = await path(st, exts=[])
    assert got["ready"] and titles(got) == ["目标", "布置", "基础回合", "基础结束"]
    rows = (await call("GET", f"/kbs/{kb.id}/lesson-check")).json()["rows"]
    found = {(x["players"], *x["exts"]): x["issues"] for x in rows}
    assert found[(2,)] == ["MISSING_DEMO"] and found[(2, "风暴海扩展")] == [
        "MISSING_END",
        "MISSING_DEMO",
    ]
    end = {"kind": "END", "title": "风暴结束", "text": "弃牌。", "refs": ["S05"]}
    await add(kb.id, [end | {"when": {"exts": ["E0"]}}])
    assert titles(await path(st))[2:] == ["风暴回合", "风暴结束"]
    bad = end | {"when": {"exts": ["E9"]}}
    assert (await call("POST", f"/kbs/{kb.id}/lesson", bad)).status_code == 422


async def test_changes_while_learning(st: Setup):
    """AC-10：看过的改了才提示；没看过的直接用新版；只改排序不提示；删掉的跳过。"""
    out = await add(st.kb.id)
    first = await path(st)
    seen = {x["id"]: x["rev"] for x in first["units"][:2]}
    base = f"/kbs/{st.kb.id}"
    rows = {x["title"]: x for x in out["lesson"]}
    for title in ("目标", "结束"):
        x = rows[title]
        r = await call("PUT", f"{base}/lesson/{x['id']}", body(x, text="改过的话。"))
        assert r.status_code == 200, r.text
    order = [x["id"] for x in reversed(out["lesson"])]
    r = await call("PUT", f"{base}/lesson-order", {"ids": order})
    assert [x["id"] for x in r.json()["lesson"]] == order
    assert (await call("PUT", f"{base}/lesson-order", {"ids": order[1:]})).status_code == 409
    got = await path(st, seen=seen)
    assert [x["title"] for x in got["units"] if x["changed"]] == ["目标"]
    assert titles(got)[:4] == ["结束", "装货", "两人布置", "目标"]
    await call("DELETE", f"{base}/lesson/{rows['停靠费']['id']}")
    assert "停靠费" not in titles(await path(st, seen=seen))


async def test_counts_without_users(st: Setup):
    """统计看过、看例子、请店员、提问的次数，不记是谁。"""
    of = ids(await add(st.kb.id))
    await unit(st, of["装货"])
    await unit(st, of["装货"])
    for event in ("EXAMPLE", "STAFF"):
        r = await call(
            "POST",
            f"/lessons/{st.edition.id}/units/{of['装货']}/events",
            {"players": 2, "event": event},
            by=st.alice,
        )
        assert r.status_code == 204, r.text
    (row,) = (await call("GET", f"/kbs/{st.kb.id}/lesson-check")).json()["stats"]
    assert row == {"id": of["装货"], "seen": 2, "example": 1, "asked": 0, "staff": 1}


# ---------- 维护 ----------


async def test_who_and_what_can_be_edited(st: Setup):
    """没有权限 403；已退役 409；依据不可用、内容不合格 422；最多 200 个。"""
    path_ = f"/kbs/{st.kb.id}/lesson"
    assert (await call("POST", path_, STEPS[0], by=CLERK)).status_code == 403
    for ref in ("S99", "P03"):
        r = await call("POST", path_, STEPS[0] | {"refs": [ref]})
        assert (r.status_code, r.json()["code"]) == (422, "RUL_KB_REF")
    for bad in (
        {"text": "字" * 201},
        {"stage": "LATER"},
        {"trigger": "多余的提示"},
        {"stage": "ROLE"},
        {"when": {"min_players": 4, "max_players": 2}},
    ):
        assert (await call("POST", path_, STEPS[0] | bad)).status_code == 422, bad
    async with UnitOfWork() as s:
        s.add_all(
            RuleLessonStep(
                id=uuid.uuid4(),
                kb_id=st.kb.id,
                position=i,
                kind="GOAL",
                title="目标",
                text="x",
                refs=["S01"],
            )
            for i in range(1, 201)
        )
    assert (await call("POST", path_, STEPS[0])).json()["code"] == "RUL_LESSON_MAX"
    async with UnitOfWork() as s:
        (await s.get(RuleKb, st.kb.id)).status = "RETIRED"
    assert (await call("POST", path_, STEPS[0])).json()["code"] == "RUL_KB_RETIRED"


async def test_basis_changes_need_confirming(st: Setup):
    """AC-11：改小节（含合并小节）、删补丁卡，只有引用它的单元退回待确认。"""
    kb_id = await tested(st)
    await add(kb_id)

    async def waiting() -> dict[str, str]:
        rows = (await call("GET", f"/kbs/{kb_id}")).json()["lesson"]
        return {x["kind"]: x["note"] for x in rows if not x["confirmed"]}

    r = await call("PUT", f"/kbs/{kb_id}/sections/S05", {"title": "结束一", "text": "弃到 5 张。"})
    assert r.status_code == 200, r.text
    assert await waiting() == {"END": "CHANGED"}
    r = await call("DELETE", f"/kbs/{kb_id}/patches/P01")
    rows = {x["kind"]: x for x in r.json()["lesson"]}
    assert rows["PITFALL"]["refs"] == ["S03"] and not rows["PITFALL"]["confirmed"]
    assert await waiting() == {"END": "CHANGED", "PITFALL": "CHANGED"}


async def test_copy_and_delete(st: Setup):
    """复制时带上角色、单元、确认状态和学完测试的题（不带结果）；删草稿时一起删。"""
    await call("PUT", f"/kbs/{st.kb.id}/roles", {"roles": ROLES})
    await add(st.kb.id)
    async with UnitOfWork() as s:
        s.add(
            RuleLessonTest(
                id=uuid.uuid4(),
                kb_id=st.kb.id,
                position=1,
                question="怎么赢",
                expect="集灯塔",
                refs=["S01"],
                when={"players": 2},
                grade="WRONG",
                answer="不知道",
                note="讲错",
            )
        )
    new = (await call("POST", f"/kbs/{st.kb.id}/copy")).json()["id"]
    got = (await call("GET", f"/kbs/{new}")).json()
    assert got["lesson_ready"] and [x["code"] for x in got["roles"]] == ["CAT", "OWL"]
    (t,) = (await call("GET", f"/kbs/{new}/lesson-check")).json()["tests"]
    assert (t["question"], t["grade"], t["answer"], t["note"]) == ("怎么赢", None, None, None)
    assert (await call("DELETE", f"/kbs/{new}")).status_code < 300
    async with UnitOfWork() as s:
        for model in (RuleLessonStep, RuleLessonTest):
            assert not await s.scalar(select(func.count()).where(model.kb_id == uuid.UUID(new)))


# ---------- 来历（AC-13、14） ----------


async def test_origin_needed_to_publish(st: Setup):
    kb_id = await tested(st)
    await review_all(kb_id)
    async with UnitOfWork() as s:
        for x in await s.scalars(select(RuleSection).where(RuleSection.kb_id == uuid.UUID(kb_id))):
            x.origin = None if x.code in ("S01", "S02") else x.origin
    assert (await call("GET", f"/kbs/{kb_id}")).json()["blockers"] == ["ORIGIN"]
    r = await call("POST", f"/kbs/{kb_id}/publish")
    assert (r.status_code, r.json()["code"]) == (409, "RUL_KB_ORIGIN")
    path_ = f"/kbs/{kb_id}/origins"
    r = await call("PUT", path_, {"codes": ["S99"], "origin": "EDITED"})
    assert r.status_code == 422
    assert (
        await call("PUT", path_, {"codes": ["S01"], "origin": "EDITED"}, by=CLERK)
    ).status_code == 403
    r = await call("PUT", path_, {"codes": ["S01", "S02"], "origin": "TRANSCRIBED"})
    assert r.json()["blockers"] == [] and r.json()["tested"]  # 不作废测试
    assert (await call("POST", f"/kbs/{kb_id}/publish")).status_code == 200


async def test_origin_shown_and_set_by_edits(st: Setup):
    """条目显示来历；已发布的补标后马上生效；改原文自动标为整理过，合并小节也是。"""
    mock.replies = [STORM]
    msg = await ask(st, "风暴会怎样")

    async def origin() -> str:
        r = await call("GET", f"/messages/{msg.id}/entries", by=st.alice)
        return r.json()[0]["origin"]

    assert await origin() == "ORIGINAL"
    await call("PUT", f"/kbs/{st.kb.id}/origins", {"codes": ["S04"], "origin": "TRANSCRIBED"})
    assert await origin() == "TRANSCRIBED"
    kb_id = await tested(st)
    r = await call("PUT", f"/kbs/{kb_id}/sections/S05", {"title": "结束一", "text": "弃到 5 张。"})
    got = {x["code"]: x["origin"] for x in r.json()["sections"]}
    assert (got["S05"], got["S07"], got["S06"]) == ("EDITED", "EDITED", "ORIGINAL")


async def test_lesson_edits_keep_the_test(st: Setup):
    """AC-14：改讲解、角色和顺序，发布前测试都不作废。"""
    kb_id = await tested(st)
    out = await add(kb_id)
    await call("PUT", f"/kbs/{kb_id}/roles", {"roles": ROLES})
    await call("PUT", f"/kbs/{kb_id}/lesson-order", {"ids": [x["id"] for x in out["lesson"]][::-1]})
    assert (await call("GET", f"/kbs/{kb_id}")).json()["tested"]


def test_file_checks():
    """讲解的依据、扩展、角色要存在；易错点不能引用讲解。"""
    ok = {**STEPS[0], "when": {"max_players": 2}}
    assert kb_file("G0001-V01", lesson=[ok]).lesson[0].stage == "OPENING"
    for bad in (
        {"lesson": [STEPS[0] | {"refs": ["U1"]}]},
        {"lesson": [STEPS[0] | {"when": {"exts": ["E9"]}}]},
        {"roles": [ROLES[0], ROLES[0]]},
        {"quiz": [{"question": "怎么赢", "expect": "灯塔", "refs": ["S99"], "players": 2}]},
        {
            "patches": [
                {**dict(code="P09", kind="PITFALL", text="x", basis="讲解"), "sections": ["U1"]}
            ]
        },
    ):
        with pytest.raises(ValidationError):
            kb_file("G0001-V01", **bad)


# ---------- 提问和讲解的联系 ----------


async def learn(st: Setup, question: str, unit_id: str | None, by: Any = None, **at: Any) -> Any:
    return await service.ask(
        RuleAskIn(
            edition_id=st.edition.id,
            question=question,
            lesson=LessonAt(**({"players": 2, "unit_id": unit_id} | at)),
        ),
        principal=by or st.alice,
        key=str(uuid.uuid4()),
    )


async def test_question_carries_the_unit(st: Setup):
    """AC-06、07：模型收到正在看的单元，并注明只是背景；规则资料里没有讲解；引用只能来自规则。"""
    wrong = STEPS[3] | {"text": "每回合最多装 9 箱。"}
    of = ids(await add(st.kb.id, [*STEPS[:3], wrong, *STEPS[4:]]))
    mock.replies = [STORM, STORM, STORM]
    out = await learn(st, "这句是什么意思", of["装货"])
    system, user = mock.calls[0]
    assert "讲解《装货》" in user and "9 箱" in user and "已有 2 箱时" in user
    assert "不是规则依据" in user and "9 箱" not in system
    assert [x.code for x in await stored_cites(out.id)] == ["S04"]
    async with UnitOfWork() as s:
        msg = await s.get(QaMessage, out.id)
        assert msg.unit_id == uuid.UUID(of["装货"]) and msg.follow_up
        event = (await s.scalars(select(Outbox).where(Outbox.event_type == "RULES_ASKED"))).all()
        assert event[-1].payload["learning"] is True and "装货" not in str(event[-1].payload)
    # 不带单元的提问不用带单元的旧回答，提示词里也没有讲解
    await ask(st, "这句是什么意思")
    assert len(mock.calls) == 2 and "讲解" not in mock.calls[1][1]
    # 不适合本桌、没确认的单元不带，照常回答
    await learn(st, "风暴会怎样", of["多人布置"])
    assert "讲解《" not in mock.calls[2][1]
    (row,) = (await call("GET", f"/kbs/{st.kb.id}/lesson-check")).json()["stats"]
    assert (row["id"], row["asked"]) == (of["装货"], 1)


async def stored_cites(message_id: uuid.UUID) -> Any:
    async with UnitOfWork() as s:
        return service._restore(await s.get(QaMessage, message_id)).cites


async def test_answer_links_to_the_unit(st: Setup):
    """AC-08：引用正好是单元的依据时附"看这一步的讲解"；不适合本桌、正在看的不附。"""
    storm = {
        "kind": "ACTION",
        "stage": "LATER",
        "trigger": "掷出风暴",
        "title": "风暴",
        "text": "后退 4 格。",
        "refs": ["S04"],
    }
    of = ids(await add(st.kb.id, [*STEPS, storm]))
    mock.replies = [STORM] * 4
    out = await learn(st, "风暴会怎样", None)
    assert out.explain is not None and out.explain.title == "风暴"
    # 复用旧回答时按自己这一桌重新匹配
    again = await learn(st, "风暴会怎样", None, players=3)
    assert again.explain is not None and len(mock.calls) == 1
    assert (await learn(st, "风暴会怎样", None, players=1)).explain is None
    assert (await learn(st, "风暴是什么", of["风暴"])).explain is None
    await unconfirm(of["风暴"])
    assert (await learn(st, "风暴会怎样", None)).explain is None


async def test_expansion_table_links_only_its_units(st: Setup):
    """没带本桌情况时按桌上登记的人数；登记人数超出路线时不附。"""
    await add(st.kb.id)
    mock.replies = [STORM]
    assert (await ask(st, "风暴会怎样", by=await seat("dan", st.tables, "T002"))).explain is None


# ---------- 起草和学完测试 ----------


async def job_of(st: Setup, kind: str, key: str = "k") -> AgtJob:
    async with client(MANAGER) as c:
        r = await c.post(
            f"/api/v1/agt/wb/{kind}",
            json={"kb_id": str(st.kb.id)},
            headers={"Idempotency-Key": key},
        )
    assert r.status_code == 200, r.text
    await jobs.join_all()
    async with UnitOfWork() as s:
        return await s.get(AgtJob, uuid.UUID(r.json()["id"]))  # type: ignore[return-value]


async def test_draft_for_published_kb(st: Setup):
    """给线上版起草：全部待确认，确认完即可用；测试结果不作废；审计没有原文。"""
    job = await job_of(st, "rule-lessons")
    assert (job.status, job.error) == ("DONE", None)
    assert job.result["lesson"] == 7 and job.result["cost_micro"] > 0
    assert job.result["quiz"] == {"RIGHT": 3}
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()
    assert len(out["lesson"]) == 7 and not any(x["confirmed"] for x in out["lesson"])
    assert out["lesson"][-1]["trigger"] == "示例情况" and not (await path(st))["ready"]
    for x in out["lesson"]:
        out = (await call("PUT", f"/kbs/{st.kb.id}/lesson/{x['id']}", body(x))).json()
    assert out["lesson_ready"] and out["tested"] and out["status"] == "PUBLISHED"
    assert (await path(st))["ready"]
    async with UnitOfWork() as s:
        logs = list(await s.scalars(select(AuditLog).where(AuditLog.action.like("rul.lesson.%"))))
    assert {x.action for x in logs} == {"rul.lesson.draft", "rul.lesson.save"}
    assert not any("灯塔" in str(x.after) or "示例讲解" in str(x.after) for x in logs)


async def test_retry_keeps_confirmed_units(st: Setup, monkeypatch):
    """审查 S31-1：测试没做完不算起草失败；中断后重试不再写入，店长改好的留着。"""
    real = build._quiz

    async def broken(*_: Any) -> Any:
        raise RuntimeError("中断")

    monkeypatch.setattr(build, "_quiz", broken)
    job = await job_of(st, "rule-lessons")
    assert job.status == "FAILED"
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()
    for x in out["lesson"]:
        out = (
            await call("PUT", f"/kbs/{st.kb.id}/lesson/{x['id']}", body(x, text="店长改过。"))
        ).json()

    async def stopped(*_: Any) -> Any:
        raise build.BuildStop("BUDGET")

    async with UnitOfWork() as s:
        found = await s.scalar(select(RuleBuild).where(RuleBuild.kind == "LESSON"))
    assert found is not None and found.lesson_written == 7
    calls = mock_build.reply
    monkeypatch.setattr(mock_build, "reply", lambda *_: pytest.fail("不该再调用模型"))

    async def progress(*_: Any) -> None: ...

    monkeypatch.setattr(build, "_quiz", stopped)
    got = await build.run(found.id, MANAGER, progress)
    assert (got["lesson"], got["quiz_stop"]) == (7, "BUDGET")
    monkeypatch.setattr(mock_build, "reply", calls)
    monkeypatch.setattr(build, "_quiz", real)
    again = (await call("GET", f"/kbs/{st.kb.id}")).json()["lesson"]
    assert [x["id"] for x in again] == [x["id"] for x in out["lesson"]]
    assert all(x["confirmed"] and x["text"] == "店长改过。" for x in again)


async def test_old_task_does_not_overwrite_confirmed(st: Setup, monkeypatch):
    """复审 S31-4：起草失败后店长自己写好并确认了，再重试旧任务不盖掉。"""
    real = build._make_lesson

    async def broken(*_: Any) -> Any:
        raise RuntimeError("中断")

    monkeypatch.setattr(build, "_make_lesson", broken)
    assert (await job_of(st, "rule-lessons")).status == "FAILED"
    monkeypatch.setattr(build, "_make_lesson", real)
    advance(1)
    of = ids(await add(st.kb.id))
    async with UnitOfWork() as s:
        found = await s.scalar(select(RuleBuild).where(RuleBuild.kind == "LESSON"))
        for x in await lesson.steps_of(s, st.kb.id):
            x.confirmed_at = clock.now()
    assert found is not None

    async def progress(*_: Any) -> None: ...

    # 起草前就停下，不花模型费用
    monkeypatch.setattr(mock_build, "reply", lambda *_: pytest.fail("不该调用模型"))
    with pytest.raises(build.BuildStop) as e:
        await build.run(found.id, MANAGER, progress)
    assert e.value.code == "LESSON_CHANGED"
    async with UnitOfWork() as s:
        assert {str(x.id) for x in await lesson.steps_of(s, st.kb.id)} == set(of.values())


async def test_quiz_finds_gaps_and_mistakes(st: Setup, monkeypatch):
    """AC-15：只给开局前的单元；答错的单元退回待确认，漏讲的列出，不影响发布。"""
    of = ids(await add(st.kb.id))
    asked = [("怎么赢", "S01"), ("能装几箱", "S02"), ("停靠付多少", "S03")]
    async with UnitOfWork() as s:
        s.add_all(
            RuleLessonTest(
                id=uuid.uuid4(),
                kb_id=st.kb.id,
                position=i,
                question=q,
                expect="答案",
                refs=[ref],
                when={"players": 2, "exts": []},
            )
            for i, (q, ref) in enumerate(asked, start=1)
        )
    real, told = mock_build.reply, []

    def fake(system: str, user: str) -> Any:
        if '{"answers":[' in system:
            told.append(user)
            rows = [("集灯塔", [1]), ("装 5 箱", [3]), (None, [])]
            return {
                "answers": [
                    {"n": n, "answer": a, "used": u} for n, (a, u) in enumerate(rows, start=1)
                ]
            }
        if '"grade"' in system + user:
            return {
                "results": [
                    {"n": 1, "grade": "RIGHT", "note": ""},
                    {"n": 2, "grade": "WRONG", "note": "数量不对"},
                ]
            }
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", fake)
    job = await job_of(st, "rule-quizzes")
    assert job.status == "DONE" and job.result["quiz"] == {"RIGHT": 1, "WRONG": 1, "MISS": 1}
    assert "两人布置" in told[0] and "多人布置" not in told[0] and "停靠费是" not in told[0]
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()
    assert {x["title"]: x["note"] for x in out["lesson"] if not x["confirmed"]} == {"装货": "TEST"}
    assert out["tested"] and out["status"] == "PUBLISHED"
    tests = (await call("GET", f"/kbs/{st.kb.id}/lesson-check")).json()["tests"]
    assert [x["grade"] for x in tests] == ["RIGHT", "WRONG", "MISS"]
    # 答错的那一段先跳过，教学不关闭；改好并保存后重新讲
    got = await path(st)
    assert got["ready"] and [x["title"] for x in got["units"] if not x["available"]] == ["装货"]
    x = next(x for x in out["lesson"] if x["id"] == of["装货"])
    await call("PUT", f"/kbs/{st.kb.id}/lesson/{x['id']}", body(x, text="最多装 3 箱。"))
    assert all(x["available"] for x in (await path(st))["units"])


def test_program_checks():
    """目录和单元：不存在的编号、扩展、角色，太长的都不要；数字对不上的写明。"""
    texts = {"S1": "每回合最多装 3 箱", "S2": "集齐 5 座灯塔"}

    def row(**kw: Any) -> dict[str, Any]:
        return {"kind": "GOAL", "stage": "OPENING", "title": "目标", "refs": ["S2"]} | kw

    plan, roles = drafting.outline(
        {
            "roles": [ROLES[0], ROLES[0], {"code": "X", "name": "没有的", "ext": "E9"}],
            "units": [
                row(),
                row(kind="TURN", title="回合", refs=["S1", "S9"], min_players=4),
                row(refs=["S9"]),
                row(kind="BGM"),
                row(stage="LATER"),
                row(exts=["E9"]),
                row(kind="ROLE", stage="ROLE", title="猫", roles=["CAT"]),
                row(kind="ROLE", stage="ROLE", roles=["X"]),
            ],
        },
        texts,
        set(),
    )
    assert [x.title for x in plan] == ["目标", "回合", "猫"] and [r.code for r in roles] == ["CAT"]
    assert "4~最多 人" in drafting.units_prompt(plan, {}) and plan[1].refs == ["S1"]
    got = drafting.units(
        {
            "steps": [
                {"n": 1, "text": "集齐 5 座", "example": None, "refs": ["S2"]},
                {"n": 2, "text": "4 人时最多装 6 箱\n\n  再出发", "refs": ["S1"]},
                {"n": 3, "text": "长" * 301, "refs": ["S1"]},
                {"n": 9, "text": "没有这个", "refs": ["S1"]},
            ]
        },
        plan,
        texts,
    )
    assert [(x.title, x.note) for x in got] == [("目标", None), ("回合", "NUMBER")]
    assert got[1].text == "4 人时最多装 6 箱\n再出发"
    reply = {"results": [{"n": 1, "ok": True}, {"n": 2, "ok": False, "reason": "漏了条件"}]}
    assert drafting.objections(reply, 3) == [None, "漏了条件", "UNSURE"]


async def test_draft_notes_and_failure(st: Setup, monkeypatch):
    """独立核对有意见的留下并写明原因；一个都没有时任务失败，旧讲解不动。"""
    await add(st.kb.id)
    real = mock_build.reply

    def fail(system: str, user: str) -> Any:
        return {"units": []} if '{"units":[' in user else real(system, user)

    monkeypatch.setattr(mock_build, "reply", fail)

    async def run() -> dict[str, Any]:
        async def quiet(n: int, text: str) -> None: ...

        async with UnitOfWork() as s:
            bid = await build.start_lesson(s, st.kb.id, actor=MANAGER)
        return await build.run(bid, MANAGER, quiet)

    with pytest.raises(build.BuildStop, match="NO_LESSON"):
        await run()
    assert (await path(st))["ready"]

    def doubt(system: str, user: str) -> Any:
        if user.startswith(compose.VERIFY):
            return {"results": [{"n": 1, "ok": False, "reason": "漏了例外"}]}
        return real(system, user)

    monkeypatch.setattr(mock_build, "reply", doubt)
    assert (await run())["lesson"] == 7
    out = (await call("GET", f"/kbs/{st.kb.id}")).json()["lesson"]
    assert out[0]["note"] == "漏了例外" and out[1]["note"] == "UNSURE"


def test_step_marks_are_not_rule_numbers():
    """复核 S31：①②③ 是步骤编号，不算规则里的数字；紧跟着的真数字仍要核对。"""
    texts = {"S01": "拿 2 箱货。"}
    item = LessonFile(kind="DEMO", stage="OPENING", title="第一回合", text="-", refs=["S01"])

    def note(text: str) -> str | None:
        reply = {"steps": [{"n": 1, "text": text, "refs": ["S01"]}]}
        return drafting.units(reply, [item], texts)[0].note

    assert note("①上船\n②2 箱货装上\n③结束") is None
    assert note("①上船\n②3 箱货装上") == "NUMBER"


def test_outline_kind_matches_stage():
    """复核 S31：种类和时机对不上的改成合法的，后台编辑时才有对应选项。"""
    base = {"title": "一步", "refs": ["S01"]}
    rows = [{"kind": k, "stage": "ROLE", "roles": ["A1"], **base} for k in ("TURN", "DEMO", "ROLE")]
    rows.append({"kind": "ROLE", "stage": "LATER", "trigger": "玩到时", **base})
    reply = {"units": rows, "roles": [{"code": "A1", "name": "船长"}]}
    found, _ = drafting.outline(reply, {"S01": "规则"}, set())
    assert [x.kind for x in found] == ["ROLE", "DEMO", "ROLE", "ACTION"]


def test_outline_follows_template():
    """开局前的按通用模板排：模型给乱了也一样；用到再看的不动。"""
    texts = {"S01": "集齐 3 座灯塔获胜。"}
    kinds = ("DEMO", "END", "ACTION", "GOAL", "SETUP", "TURN")
    base = {"title": "一步", "refs": ["S01"]}
    rows = [{"kind": k, "stage": "OPENING", **base} for k in kinds]
    late = {"kind": "GOAL", "stage": "LATER", "trigger": "玩到时", **base}
    found, _ = drafting.outline({"units": [late, *rows]}, texts, set())
    assert [x.kind for x in found] == ["GOAL", "SETUP", "TURN", "ACTION", "END", "DEMO", "GOAL"]


def test_units_keep_outline_order():
    """审查 S31-2：回复里重复、乱序的，按目录的顺序，每个只要一次。"""
    texts = {"S01": "集齐 3 座灯塔获胜。"}
    items = [
        LessonFile(kind="GOAL", stage="OPENING", title=t, text="-", refs=["S01"])
        for t in ("一", "二")
    ]
    reply = {"steps": [{"n": n, "text": f"第{n}段。", "refs": ["S01"]} for n in (2, 1, 1)]}
    assert [x.title for x in drafting.units(reply, items, texts)] == ["一", "二"]


async def test_expansion_raises_player_limit(st: Setup):
    """人数按用到的扩展算：登记过的看登记，没登记的看规则库里写的；最佳人数以基础版为准。"""
    storm = await expansion(st, "风暴海")
    kb = await with_expansions(st, ("风暴海扩展", storm.code), ("远洋扩展", None))
    async with UnitOfWork() as s:
        row = await s.get(RuleKb, kb.id)
        assert row
        first, second = row.includes
        row.includes = [first, second | {"min_players": 1, "max_players": 6}]
        got = await lesson.players_of(s, row, frozenset({"E0"}))
        assert sorted(got.counts) == [2, 3, 4]
        got = await lesson.players_of(s, row, frozenset({"E1"}))
        assert sorted(got.counts) == [1, 2, 3, 4, 5, 6]
    known = [x | {"refs": ["S01"]} for x in STEPS]  # 这份规则没有 S07
    await add(kb.id, known)
    seen = await path(st, exts=["E1"], players=6)
    assert seen["counts"] == [1, 2, 3, 4, 5, 6] and seen["max_with_exts"] == 6
    base = await path(st, exts=[], players=6)
    assert (base["ready"], base["counts"], base["max_with_exts"]) == (False, [2, 3, 4], 6)


# ---------- 图片素材 ----------

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()


async def test_art(st: Setup, monkeypatch: pytest.MonkeyPatch):
    """AC-19、20：只返回单元用到的素材，权限和看讲解一样；格式、大小、写法不对的拒绝。"""
    scene = "▶ 牌 8 [9]｜8点｜暗牌不算\n▶ 牌 8 9｜17点｜翻开"
    steps = [STEPS[0] | {"text": f"{STEPS[0]['text']}\n{scene}"}, *STEPS[1:]]
    of = ids(await add(st.kb.id, steps))
    url = f"/kbs/{st.kb.id}/art"
    for name in ("8", "背面", "没用到"):
        r = await call("PUT", url, {"name": name, "data_url": PNG}, by=MANAGER)
        assert r.status_code == 200, r.text
    r = await call("PUT", url, {"name": "8", "data_url": PNG}, by=MANAGER)
    assert len(r.json()) == 3  # 同名替换，不多一张
    got = (await unit(st, of["目标"])).json()
    assert {x["name"]: x["src"] for x in got["art"]} == {"8": PNG, "背面": PNG}
    assert (await unit(st, of["停靠费"])).json()["art"] == []
    assert (await unit(st, of["目标"], await customer("bob"))).status_code == 403
    big = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 60_000).decode()
    svg = "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode()
    for bad in (big, svg, PNG.replace("png", "webp"), "data:image/png;base64,@@"):
        assert (
            await call("PUT", url, {"name": "8", "data_url": bad}, by=MANAGER)
        ).status_code == 400
    assert (await call("PUT", url, {"name": "a b", "data_url": PNG}, by=MANAGER)).status_code == 422
    assert (await call("GET", url, by=st.alice)).status_code == 403
    # 满了不能再加新的，同名的仍可替换
    monkeypatch.setattr(art_service, "ART_MAX", 3)
    r = await call("PUT", url, {"name": "多一张", "data_url": PNG}, by=MANAGER)
    assert (r.status_code, r.json()["code"]) == (400, "RUL_ART_FULL")
    assert (await call("PUT", url, {"name": "8", "data_url": PNG}, by=MANAGER)).status_code == 200
    r = await call("DELETE", f"{url}?name=8", by=MANAGER)
    assert [x["name"] for x in r.json()] == sorted(["背面", "没用到"])
    assert (await call("DELETE", f"{url}?name=8", by=MANAGER)).status_code == 404
    with pytest.raises(ValueError, match="写法不对"):
        LessonEdit(**(STEPS[0] | {"text": "一句。\n▶ 牌 8"}))
