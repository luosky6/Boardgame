"""S35 计分表的接口、存对局、发布检查（S35-AC-07~13）。用自编桌游《星港商人》。"""

import base64
import uuid
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.models import GameMatch, GameTitle
from app.gam.schemas import MyResultIn, PlaceIn
from app.gam.service import match_photos, matches
from app.plt.models import AuditLog
from app.rul.models import ScoreSheet
from app.rul.schemas import RuleArtIn
from app.rul.score import SheetFile
from app.rul.score_schemas import ScoreMatchIn
from app.rul.service import art, score_sheets
from app.rul.service import kb as kbs
from app.ses import service as ses
from app.ses.schemas import MoveIn
from tests.gam.helpers import CLERK, MANAGER, make_copy
from tests.gam.test_match_photos import PHOTO
from tests.plt.helpers import client
from tests.rul.helpers import SECTIONS, Setup, draft, publish, seat, setup
from tests.rul.test_whole import expansion
from tests.ses.helpers import customer, error

pytestmark = pytest.mark.asyncio

API = "/api/v1/rul/sheets"
DAY = timedelta(days=1)


def cells(lights: int, gold: int) -> dict[str, int]:
    return {"lights": lights, "gold": gold}


def file(code: str, **kw: Any) -> SheetFile:
    def case(name: str, rows: list[dict[str, int]], totals: list[int], win: list[int]) -> Any:
        return {
            "name": name,
            "input": {"rounds": [rows]},
            "expect": {"totals": totals, "winners": win},
        }

    data = {
        "edition_code": code,
        "name": "星港商人",
        "items": [
            {
                "kind": "COUNT",
                "key": "lights",
                "name": "灯塔",
                "how": "每座 5 分",
                "refs": ["S01"],
                "per": 5,
            },
            {
                "kind": "POINTS",
                "key": "gold",
                "name": "金币",
                "how": "每枚 1 分",
                "refs": ["S03", "P01"],
            },
        ],
        "ties": [{"item": "lights", "name": "灯塔", "refs": ["S01"]}],
        "tie_note": "灯塔多的获胜",
        "scope": "只算基础版",
        "refs": ["S01"],
        "cases": [
            case("普通", [cells(2, 3), cells(1, 1)], [13, 6], [0]),
            case("平局", [cells(1, 0), cells(0, 5)], [5, 5], [0]),
            case("边界", [cells(0, 0), cells(0, 0)], [0, 0], [0, 1]),
        ],
    }
    return SheetFile.model_validate(data | kw)


async def add(st: Setup, **kw: Any) -> uuid.UUID:
    async with UnitOfWork() as s:
        return (await score_sheets.import_sheet(s, file(st.edition.code, **kw), actor=MANAGER)).id


async def release(sheet_id: uuid.UUID) -> None:
    async with UnitOfWork() as s:
        await score_sheets.publish(s, sheet_id, actor=MANAGER)


async def ready() -> tuple[Setup, uuid.UUID]:
    st = await setup()
    sheet_id = await add(st)
    await release(sheet_id)
    return st, sheet_id


async def status(sheet_id: uuid.UUID) -> str:
    async with UnitOfWork() as s:
        return (await s.get_one(ScoreSheet, sheet_id)).status


async def save(p: Principal, sheet_id: uuid.UUID, **kw: Any) -> Any:
    data = {
        "input": {"rounds": [[cells(2, 3), cells(1, 1)]]},
        "labels": ["红", None],
    } | kw
    async with UnitOfWork() as s:
        return await score_sheets.save_match(
            s, sheet_id, ScoreMatchIn.model_validate(data), principal=p
        )


async def leave_table(st: Setup, p: Principal) -> None:
    """顾客结账离桌：把座位直接改成已结束。"""
    from app.ses.models import CLOSED, Seat

    async with UnitOfWork() as s:
        for x in await s.scalars(select(Seat).where(Seat.user_id == p.user_id)):
            x.status = CLOSED


async def test_who_can_use() -> None:
    """S35-AC-07：在桌、当天离桌的顾客可以；没入桌的不行；店员要有 rul.ask。"""
    st, sheet_id = await ready()
    body = {"rounds": [[cells(2, 3), cells(1, 1)]]}
    async with client(st.alice) as c:
        got = (await c.get(f"{API}/{st.edition.id}")).json()
        assert got["id"] == str(sheet_id) and got["photo"] is False and "cases" not in got
        assert {x["code"] for x in got["cites"]} == {"S01", "S03", "P01"}
        r = await c.post(f"{API}/{sheet_id}/score", json=body)
        assert r.status_code == 200 and [p["total"] for p in r.json()["players"]] == [13, 6]
        games = (await c.get("/api/v1/rul/games")).json()["games"]
        assert [g["has_sheet"] for g in games] == [True]
        assert (await c.get(API)).status_code == 403
        assert (
            await c.post(f"{API}/{sheet_id}/disable", headers={"Idempotency-Key": "x"})
        ).status_code == 403
    await leave_table(st, st.alice)
    async with client(st.alice) as c:
        assert (await c.post(f"{API}/{sheet_id}/score", json=body)).status_code == 200
    async with client(await customer("stranger")) as c:
        assert (await c.get(f"{API}/{st.edition.id}")).json()["code"] == "RUL_NOT_SEATED"
        assert (await c.post(f"{API}/{sheet_id}/score", json=body)).status_code == 403
    async with client(CLERK) as c:
        assert (await c.post(f"{API}/{sheet_id}/score", json=body)).status_code == 200
    weak = replace(CLERK, permissions=CLERK.permissions - {"rul.ask"})
    async with client(weak) as c:
        assert (await c.post(f"{API}/{sheet_id}/score", json=body)).status_code == 403


async def test_bad_input_is_422() -> None:
    st, sheet_id = await ready()
    async with client(st.alice) as c:
        r = await c.post(f"{API}/{sheet_id}/score", json={"rounds": [[cells(2, 3), cells(1, -1)]]})
        assert r.status_code == 422
        assert r.json()["details"] == {"item": "gold", "player": 1}


async def test_saved_total_is_recalculated() -> None:
    """S35-AC-08、10：总分由后端重算；同一个幂等键只存一局。"""
    st, sheet_id = await ready()
    body = {
        "input": {"rounds": [[cells(2, 3), cells(1, 1)]]},
        "labels": ["红", None],
        "total": 999,
    }
    async with client(st.alice) as c:
        for _ in range(2):
            r = await c.post(
                f"{API}/{sheet_id}/match", json=body, headers={"Idempotency-Key": "same"}
            )
            assert r.status_code == 201
    out = r.json()
    assert (out["my_score"], out["my_result"], out["players"]) == (13, "WIN", 2)
    assert out["detail"]["items"] == ["灯塔", "金币"]
    assert out["detail"]["columns"][0] == {"label": "红", "parts": [10, 3], "total": 13, "rank": 1}
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(GameMatch)) == 1


async def photo_of(p: Principal, match_id: uuid.UUID) -> str:
    async with UnitOfWork() as s:
        return await match_photos.get(s, p.user_id, match_id)  # type: ignore[arg-type]


async def test_tablemates_get_scores() -> None:
    """S35-AC-09：同桌顾客的对局里也有得分和胜负，对方可以移出；不在同桌的不能选。"""
    st, sheet_id = await ready()
    bob = await seat("bob", st.tables)
    dave = await seat("dave", st.tables, "T002")
    m = await save(st.alice, sheet_id, mates=[{"column": 1, "user_id": bob.user_id}])
    async with UnitOfWork() as s:
        await match_photos.put(s, st.alice.user_id, m.id, PHOTO)  # type: ignore[arg-type]
    assert (await error(photo_of(bob, m.id))).status_code == 404  # 照片只有记录人能看
    async with UnitOfWork() as s:
        (his,) = (await matches.mine(s, bob.user_id)).items  # type: ignore[arg-type]
        assert his.counted
        assert (his.my_score, his.my_result, his.recorded_by_me) == (6, "LOSE", False)
        assert his.detail and his.detail.columns[1].total == 6 and his.my_column == 1
        mine = MyResultIn(result="WIN", score=7)
        fixed = await matches.set_my_result(s, bob.user_id, his.id, mine)  # type: ignore[arg-type]
        assert (fixed.my_score, fixed.my_result, fixed.counted) == (7, "WIN", False)
        await matches.leave(s, bob.user_id, his.id)  # type: ignore[arg-type]
    async with UnitOfWork() as s:
        assert (await matches.mine(s, bob.user_id)).items == []  # type: ignore[arg-type]
    mate = {"column": 1, "user_id": dave.user_id}
    assert (await error(save(st.alice, sheet_id, mates=[mate]))).code == "GAM_MATCH_PLAYERS"
    for bad in (
        [{"column": 5, "user_id": bob.user_id}],
        [{"column": 1, "user_id": st.alice.user_id}],
        [{"column": 1, "user_id": bob.user_id}, {"column": 1, "user_id": dave.user_id}],
    ):
        assert (await error(save(st.alice, sheet_id, mates=bad))).code == "RUL_SCORE_PLAYERS"
    unfinished = {"rounds": [[cells(2, 3), {"gold": 1}]]}
    assert (await error(save(st.alice, sheet_id, input=unfinished))).code == "RUL_SCORE_UNFINISHED"


async def test_publish_checks() -> None:
    """S35-AC-11：依据不存在或试算不对都不能发布，指出是哪一项。"""
    st = await setup()
    good = file(st.edition.code).model_dump(mode="json")
    items = good["items"]
    lost = await add(st, items=[items[0], items[1] | {"refs": ["S99"]}])
    e = await error(release(lost))
    assert e.code == "RUL_SHEET_PROBLEMS" and "金币" in e.message and "S99" in e.message
    cases = good["cases"]
    cases[0]["expect"]["totals"] = [14, 6]
    e = await error(release(await add(st, cases=cases)))
    assert e.code == "RUL_SHEET_PROBLEMS" and "普通" in e.message
    assert await status(lost) == "DRAFT"
    async with client(MANAGER) as c:
        rows = (await c.get(API)).json()
        assert len(rows) == 2 and all(r["problems"] for r in rows)


async def test_new_version_and_disable() -> None:
    """新版取代旧版：填到一半的旧版还能算完；停用后都不能算。"""
    st, old = await ready()
    new = await add(st)
    await release(new)
    assert (await status(old), await status(new)) == ("RETIRED", "PUBLISHED")
    assert (await save(st.alice, old)).my_score == 13
    assert (await error(release(old))).code == "RUL_SHEET_STATE"
    async with UnitOfWork() as s:
        await score_sheets.disable(s, new, actor=MANAGER)
    assert (await error(release(old))).code == "RUL_SHEET_STATE"
    for x in (old, new):
        assert (await error(save(st.alice, x))).code == "RUL_SHEET_OFF"
    await release(new)
    assert await status(new) == "PUBLISHED"
    async with UnitOfWork() as s:
        actions = set(
            await s.scalars(select(AuditLog.action).where(AuditLog.target_type == "score_sheet"))
        )
    assert actions == {"rul.sheet.import", "rul.sheet.publish", "rul.sheet.disable"}


async def test_publish_and_disable_replay() -> None:
    """发布、停用走接口：返回最新列表；同一个幂等键重放不再执行一次，也不会把停用的恢复。"""
    st = await setup()
    sheet_id = await add(st)
    async with client(MANAGER) as c:

        async def call(action: str, key: str) -> Any:
            r = await c.post(f"{API}/{sheet_id}/{action}", headers={"Idempotency-Key": key})
            assert r.status_code == 200, r.text
            return r.json()

        first = await call("publish", "p1")
        assert [(x["id"], x["status"]) for x in first] == [(str(sheet_id), "PUBLISHED")]
        assert await call("publish", "p1") == first
        off = await call("disable", "d1")
        assert [x["status"] for x in off] == ["DISABLED"]
        assert await call("disable", "d1") == off
        assert await call("publish", "p1") == first
        assert await status(sheet_id) == "DISABLED"
        r = await c.post(f"{API}/{sheet_id}/disable", headers={"Idempotency-Key": "d2"})
        assert r.status_code == 409 and r.json()["code"] == "RUL_SHEET_STATE"
    async with UnitOfWork() as s:
        q = select(AuditLog.action).where(AuditLog.target_type == "score_sheet")
        done = sorted(await s.scalars(q))
    assert done == ["rul.sheet.disable", "rul.sheet.import", "rul.sheet.publish"]


async def test_kb_change_needs_review() -> None:
    """S35-AC-12：规则库发新版，引用的条目没动照常用，改了就停下来等复核。"""
    st, sheet_id = await ready()
    other = [s if s["code"] != "S02" else s | {"text": "每回合最多装 4 箱货物。"} for s in SECTIONS]
    book = {"doc": "book", "origin": "ORIGINAL"}
    pages = [book | {"page": i + 1} | s for i, s in enumerate(other)]
    await publish((await draft(st.edition.code, sections=pages)).id)
    assert await status(sheet_id) == "PUBLISHED"
    pages[2] = pages[2] | {"text": "停靠在别人的码头时，支付 2 枚金币给码头主人，不能赊账。"}
    await publish((await draft(st.edition.code, sections=pages)).id)
    assert await status(sheet_id) == "REVIEW"
    async with UnitOfWork() as s:
        (g,) = (await kbs.list_games(s, st.alice)).games
        assert not g.has_sheet
        (row,) = await score_sheets.listed(s)
        assert row.changed == ["S03"] and row.problems == []
    await release(sheet_id)
    assert await status(sheet_id) == "PUBLISHED"


async def test_older_version_cannot_replace_newer() -> None:
    st = await setup()
    first, second = await add(st), await add(st)
    await release(second)
    assert (await error(release(first))).code == "RUL_SHEET_OLDER"
    assert await status(second) == "PUBLISHED"


async def test_unchecked_patch_is_not_a_basis() -> None:
    """P03 还没有核对（PENDING），不能当依据。"""
    st = await setup()
    e = await error(release(await add(st, refs=["P03"])))
    assert e.code == "RUL_SHEET_PROBLEMS" and "P03" in e.message


async def past_visit(p: Principal, days: int = 1) -> uuid.UUID:
    """把这位顾客现在的座位改成几天前的到店，已经离桌；返回玩家编号。"""
    from app.ses.models import CLOSED, Seat

    async with UnitOfWork() as s:
        x = (await s.scalars(select(Seat).where(Seat.user_id == p.user_id))).one()
        x.status, x.business_day = CLOSED, x.business_day - timedelta(days=days)
        x.billing_end_at = x.closed_at = x.started_at
        return x.id


async def plays(p: Principal) -> list[Any]:
    async with UnitOfWork() as s:
        return await matches.plays(s, p.user_id)  # type: ignore[arg-type]


async def test_score_a_past_visit() -> None:
    """S35-AC-17、18、19：离桌后给上次到店玩过的桌游登分，记在那一天；别人的和没玩过的不行。"""
    st, sheet_id = await ready()
    bob = await seat("bob", st.tables, "T002")
    other, _, copy = await make_copy(st.world, "别的桌游")
    async with UnitOfWork() as s:
        await gam.place(s, copy.id, PlaceIn(table_id=st.tables.ids["T002"]), actor=CLERK)
    (now,) = await plays(st.alice)
    assert (now.edition_id, now.current, now.matches) == (st.edition.id, True, 0)
    mine, bobs = await past_visit(st.alice), await past_visit(bob)
    assert now.seat_id == mine
    body = {"rounds": [[cells(2, 3), cells(1, 1)]]}
    q = {"seat_id": str(mine)}
    async with client(st.alice) as c:
        assert (await c.get(f"{API}/{st.edition.id}")).status_code == 403
        assert (await c.get("/api/v1/rul/me/sheets")).json() == [str(st.edition.id)]
        r = await c.get(f"{API}/{st.edition.id}", params=q)
        assert r.status_code == 200 and r.json()["seat_id"] == str(mine)
        assert (await c.post(f"{API}/{sheet_id}/score", params=q, json=body)).status_code == 200
        r = await c.post(f"{API}/{sheet_id}/score", params={"seat_id": str(bobs)}, json=body)
        assert r.status_code == 403 and r.json()["code"] == "RUL_NOT_PLAYED"
        r = await c.post(
            "/api/v1/gam/me/matches",
            json={"title_id": str(other.id), "players": 2, "seat_id": str(bobs)},
            headers={"Idempotency-Key": "other"},
        )
        assert r.status_code == 403 and r.json()["code"] == "GAM_MATCH_VISIT"
    assert (await error(save(st.alice, sheet_id, seat_id=bobs))).code == "RUL_NOT_PLAYED"
    # bob 自己的到店，但那桌没有放过这款桌游
    assert (await error(save(bob, sheet_id, seat_id=bobs))).code == "RUL_NOT_PLAYED"
    m = await save(st.alice, sheet_id, seat_id=mine)
    (old,) = await plays(st.alice)
    assert (old.current, old.matches, old.business_day) == (False, 1, now.business_day - DAY)
    assert m.business_day == old.business_day
    # 又来了一次，坐在别的桌：上次的对局不能选这次同桌的人
    await seat("alice", st.tables, "T002")
    dave = await seat("dave", st.tables, "T002")
    pick = [{"column": 1, "user_id": dave.user_id}]
    e = await error(save(st.alice, sheet_id, seat_id=mine, mates=pick))
    assert (e.code, e.status_code) == ("GAM_MATCH_PLAYERS", 422)
    # 每日上限按那次到店的日期算
    for _ in range(29):
        await save(st.alice, sheet_id, seat_id=mine)
    assert (await error(save(st.alice, sheet_id, seat_id=mine))).code == "GAM_MATCH_LIMIT"
    await save(st.alice, sheet_id)


async def test_moving_tables_keeps_the_visit() -> None:
    """S35-AC-24：填到一半换桌，还是同一次到店，能接着算和保存；原来那桌的桌游还在。"""
    st, sheet_id = await ready()
    bob = await seat("bob", st.tables)  # 原桌还有人，桌游留在原桌
    (before,) = await plays(st.alice)
    async with UnitOfWork() as s:
        await ses.move_seats(
            s,
            MoveIn(seat_ids=[before.seat_id], target_table_id=st.tables.ids["T002"]),
            actor=MANAGER,
        )
    async with UnitOfWork() as s:
        got = await score_sheets.get(s, st.edition.id, principal=st.alice)
    assert got.seat_id == before.seat_id
    left = [{"column": 1, "user_id": bob.user_id}]  # 已经不同桌了
    e = await error(save(st.alice, sheet_id, seat_id=before.seat_id, mates=left))
    assert e.code == "GAM_MATCH_PLAYERS"
    dave = await seat("dave", st.tables, "T002")
    await save(
        st.alice,
        sheet_id,
        seat_id=before.seat_id,
        mates=[{"column": 1, "user_id": dave.user_id}],
    )
    await past_visit(st.alice)
    await save(st.alice, sheet_id, seat_id=before.seat_id)
    (after,) = await plays(st.alice)
    assert (after.seat_id, after.edition_id, after.matches) == (before.seat_id, st.edition.id, 2)


async def test_staff_playing_as_customer() -> None:
    """员工自己入座玩：算分页也要认得这次到店；带桌号的店员速算不认。"""
    st, _ = await ready()
    clerk = replace(st.alice, permissions=frozenset({"rul.ask"}))
    (now,) = await plays(st.alice)
    async with UnitOfWork() as s:
        mine = await score_sheets.get(s, st.edition.id, principal=clerk)
        quick = await score_sheets.get(
            s, st.edition.id, principal=clerk, table_id=st.tables.ids["T001"]
        )
    assert (mine.seat_id, quick.seat_id) == (now.seat_id, None)


async def test_hand_edit_is_not_counted() -> None:
    """S35-AC-21：有照片才计入；手动改过得分的不计入，改回来又计入。"""
    st, sheet_id = await ready()
    uid = st.alice.user_id
    m = await save(st.alice, sheet_id)
    assert (m.has_photo, m.counted) == (False, False)
    async with UnitOfWork() as s:
        await match_photos.put(s, uid, m.id, PHOTO)  # type: ignore[arg-type]

    async def edit(result: str, score: int) -> bool:
        async with UnitOfWork() as s:
            data = MyResultIn(result=result, score=score)  # type: ignore[arg-type]
            out = await matches.set_my_result(s, uid, m.id, data)  # type: ignore[arg-type]
            st_ = (await matches.mine(s, uid)).stats  # type: ignore[arg-type]
        assert st_.total == 1 and st_.decided == int(out.counted)
        return out.counted

    assert not await edit("WIN", 99)
    assert not await edit("LOSE", 13)
    assert await edit("WIN", 13)


async def test_early_end_needs_confirm() -> None:
    """逐轮记分没达到结束条件：玩家确认提前结束才能保存。"""
    st = await setup()
    raw = file(st.edition.code).model_dump(mode="json")
    for c in raw["cases"]:
        c["expect"]["ended"] = False
    sheet_id = await add(st, mode="ROUNDS", end={"points": 100}, cases=raw["cases"])
    await release(sheet_id)
    assert (await error(save(st.alice, sheet_id))).code == "RUL_SCORE_NOT_ENDED"
    assert (await save(st.alice, sheet_id, early=True)).my_result == "WIN"


async def test_expansion_and_player_count() -> None:
    """S35-AC-13：桌上登记了扩展时列出来；不支持的人数 422；离桌后只能存自己的。"""
    st, sheet_id = await ready()
    async with UnitOfWork() as s:
        got = await score_sheets.get(s, st.edition.id, principal=st.alice)
    assert got.expansions == [] and got.players is None  # 桌上 1 人，这款要 2 人起
    await expansion(st, "远海")
    bob = await seat("bob", st.tables)
    async with UnitOfWork() as s:
        got = await score_sheets.get(s, st.edition.id, principal=st.alice)
        assert got.expansions == ["远海"] and got.players == 2
        title = await s.get_one(GameTitle, st.kb.title_id)
        title.min_players, title.max_players = 3, 4
    assert (await error(save(st.alice, sheet_id))).code == "RUL_SCORE_PLAYERS"
    async with UnitOfWork() as s:
        title = await s.get_one(GameTitle, st.kb.title_id)
        title.min_players, title.max_players = 2, 4
    await leave_table(st, st.alice)
    mate = {"column": 1, "user_id": bob.user_id}
    assert (await error(save(st.alice, sheet_id, mates=[mate]))).code == "GAM_MATCH_PLAYERS"
    assert (await save(st.alice, sheet_id)).my_score == 13


async def test_item_art_comes_with_the_sheet() -> None:
    """计分项配的图标随计分表返回；没有上传的图片不返回，页面照常显示文字。"""
    st = await setup()
    items = file(st.edition.code).model_dump(mode="json")["items"]
    items[0]["art"], items[1]["art"] = "灯塔", "没有的图"
    sheet_id = await add(st, items=items)
    await release(sheet_id)
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n1").decode()
    async with UnitOfWork() as s:
        data = RuleArtIn(name="灯塔", data_url=png)
        await art.put(s, st.kb.store_id, st.edition.id, data, actor=MANAGER)
    async with UnitOfWork() as s:
        got = await score_sheets.get(s, st.edition.id, principal=st.alice)
    assert [(x.name, x.src) for x in got.art] == [("灯塔", png)]


async def test_photo_is_reserved() -> None:
    """拍照识别只预留接口：现在一律返回还没有开放。"""
    st, sheet_id = await ready()
    async with client(st.alice) as c:
        r = await c.post(f"{API}/{sheet_id}/photo", json={"data_url": "data:image/png;base64,"})
        assert r.status_code == 409 and r.json()["code"] == "RUL_PHOTO_OFF"
