"""S13c 对局记录（S13c spec §6：S13c-AC-01~03、06）。"""

import uuid

import pytest

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 USER_DELETED
from app.gam.schemas import MatchIn, MyResultIn
from app.gam.service import match_photos, matches
from app.iam import service as iam
from tests.gam.helpers import make_copy, make_world
from tests.gam.test_match_photos import PHOTO
from tests.gam.test_placements import drain, place, release
from tests.plt.helpers import client
from tests.ses.helpers import customer, error, identity_code, make_tables, register

pytestmark = pytest.mark.asyncio


async def record(p: Principal, title_id: uuid.UUID, **kw):  # type: ignore[no-untyped-def]
    data = {"title_id": title_id, "players": 4, **kw}
    async with UnitOfWork() as s:
        return await matches.record(s, p.user_id, MatchIn(**data))  # type: ignore[arg-type]


async def mine(p: Principal):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await matches.mine(s, p.user_id)  # type: ignore[arg-type]


@pytest.fixture
async def table():  # type: ignore[no-untyped-def]
    """T001 坐着 alice、bob、carol，桌上放着卡坦；T002 坐着 dave。"""
    tables = await make_tables("T001", "T002")
    w = await make_world()
    title, _, copy = await make_copy(w)
    people = {n: await customer(n) for n in ("alice", "bob", "carol", "dave")}
    s1 = await register(
        tables.ids["T001"],
        count=3,
        codes=[await identity_code(people[n]) for n in ("alice", "bob", "carol")],
    )
    await register(tables.ids["T002"], count=1, codes=[await identity_code(people["dave"])])
    await place(copy.id, tables.ids["T001"])
    return people, title, w, s1


async def test_record_with_tablemates(table) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-01：本桌桌游与同桌可选；选不在同桌的人、人数不够 422；每天 30 局。"""
    people, title, w, _ = table
    alice, bob, carol, dave = (people[n] for n in ("alice", "bob", "carol", "dave"))
    async with UnitOfWork() as s:
        opts = await matches.options(s, alice.user_id)
    assert opts.at_table and [t.name for t in opts.titles] == ["卡坦"]
    assert {m.user_id for m in opts.mates} == {bob.user_id, carol.user_id}
    assert all(m.display.startswith("同桌顾客 ") for m in opts.mates)  # 默认不允许展示昵称
    out = await record(alice, title.id, mates=[bob.user_id, carol.user_id], result="WIN", score=10)
    assert out.recorded_by_me and out.my_result == "WIN" and len(out.mates) == 2
    assert (await error(record(alice, title.id, mates=[dave.user_id]))).code == "GAM_MATCH_PLAYERS"
    e = await error(record(alice, title.id, players=2, mates=[bob.user_id, carol.user_id]))
    assert e.code == "GAM_MATCH_PLAYERS" and e.status_code == 422
    async with UnitOfWork() as s:
        assert not (await matches.options(s, uuid.uuid4())).at_table  # 不在桌
    for _ in range(29):
        await record(alice, title.id)
    assert (await error(record(alice, title.id))).code == "GAM_MATCH_LIMIT"
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/gam/me/matches",
            json={"title_id": str(title.id), "players": 2},
            headers={"Idempotency-Key": "m1"},
        )
        assert r.status_code == 409


async def test_participants_view_edit_leave(table) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-02：被记的人看到（无记录人、备注）；改自己结果；退出；记录人删除；无关的人 404。"""
    people, title, _, _ = table
    alice, bob, carol, dave = (people[n] for n in ("alice", "bob", "carol", "dave"))
    m = await record(alice, title.id, mates=[bob.user_id, carol.user_id], note="好玩")
    (b,) = (await mine(bob)).items
    assert (b.id, b.recorded_by_me, b.mates, b.note, b.my_result) == (m.id, False, [], None, "NONE")
    async with UnitOfWork() as s:
        out = await matches.set_my_result(s, bob.user_id, m.id, MyResultIn(result="LOSE", score=3))
    assert (out.my_result, out.my_score) == ("LOSE", 3)
    async with UnitOfWork() as s:
        await matches.leave(s, carol.user_id, m.id)
    assert (await mine(carol)).items == []
    assert len((await mine(alice)).items[0].mates) == 1
    async with UnitOfWork() as s:
        e = await error(matches.set_my_result(s, dave.user_id, m.id, MyResultIn(result="WIN")))
    assert e.status_code == 404
    async with client(alice) as c:
        assert (await c.delete(f"/api/v1/gam/me/matches/{m.id}/me")).status_code == 204
    assert (await mine(bob)).items == [] and (await mine(alice)).items == []


async def test_stats_only_count_decided(table) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-03：总局数、常玩算全部；胜率只算记了胜负、有结算照片的局（S35 §4.5）。"""
    people, title, w, _ = table
    alice = people["alice"]
    other, _, _ = await make_copy(w, "璀璨宝石")
    await record(alice, title.id, result="WIN")
    await record(alice, title.id, result="LOSE")
    await record(alice, other.id, result="NONE")
    before = await mine(alice)
    assert (before.stats.total, before.stats.decided) == (3, 0)
    async with UnitOfWork() as s:
        for m in before.items:
            await match_photos.put(s, alice.user_id, m.id, PHOTO)
    st = (await mine(alice)).stats
    assert (st.total, st.decided, st.wins, st.win_rate) == (3, 2, 1, 0.5)
    assert [(t.name, t.matches) for t in st.top_titles] == [("卡坦", 2), ("璀璨宝石", 1)]
    async with client(alice) as c:
        r = await c.get("/api/v1/gam/me/matches")
        assert r.status_code == 200 and r.json()["stats"]["total"] == 3


async def test_user_deleted(table) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-06：注销删除参与记录；只有他一人的对局删除，有别人的保留。"""
    people, title, _, s1 = table
    alice, bob = people["alice"], people["bob"]
    shared = await record(alice, title.id, mates=[bob.user_id])
    await record(alice, title.id)
    await release(s1)  # 离桌后才能注销
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=alice) == []
    await drain()
    (b,) = (await mine(bob)).items
    assert b.id == shared.id
    assert (await mine(alice)).items == []
