"""S16 顾客评分（S16-AC-04~07）。"""

import pytest

from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 USER_DELETED
from app.gam import service
from app.gam.schemas import GamSettings, MatchIn
from app.gam.service import matches, ratings
from app.gam.service import settings as gam_settings
from app.iam import service as iam
from tests.gam.helpers import MANAGER, make_copy, make_world
from tests.gam.test_placements import drain, place
from tests.plt.helpers import client
from tests.ses.helpers import advance, customer, error, identity_code, register
from tests.ses.test_checkout import _cash, _start
from tests.txn.helpers import setup_pricing

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def table():  # type: ignore[no-untyped-def]
    """T001 坐着 alice、bob、carol，桌上放着卡坦；dave 没上桌。"""
    t = await setup_pricing()
    w = await make_world()
    catan, _, copy = await make_copy(w)
    gems, _, _ = await make_copy(w, "璀璨宝石")
    people = {n: await customer(n) for n in ("alice", "bob", "carol", "dave")}
    sess = await register(
        t.ids["T001"],
        count=3,
        codes=[await identity_code(people[n]) for n in ("alice", "bob", "carol")],
    )
    await place(copy.id, t.ids["T001"])
    return people, catan, gems, sess


async def _rate(p, title_id, stars):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await ratings.rate(s, p.user_id, title_id, stars)


async def _summary(title_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return (await service.get_title(s, title_id)).rating


async def _prompt(p):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await ratings.rate_prompt(s, p.user_id)


async def test_only_players_rate(table) -> None:  # type: ignore[no-untyped-def]
    """S16-AC-04：没玩过拒绝；在桌玩过、对局记录过的可以；改分只算一个；撤销。"""
    people, catan, gems, _ = table
    alice, dave = people["alice"], people["dave"]
    e = await error(_rate(dave, catan.id, 5))
    assert e.code == "GAM_RATING_NOT_PLAYED"
    await _rate(alice, catan.id, 5)
    await _rate(alice, catan.id, 3)
    s = await _summary(catan.id)
    assert (s.count, s.dist) == (1, [0, 0, 1, 0, 0])
    async with UnitOfWork() as ss:
        await matches.record(ss, dave.user_id, MatchIn(title_id=gems.id, players=2))  # type: ignore[arg-type]
    await _rate(dave, gems.id, 4)
    async with client(alice) as c:
        body = (await c.get(f"/api/v1/gam/titles/{catan.id}")).json()
        assert (body["my_rating"], body["can_rate"]) == (3, True)
        assert (await c.delete(f"/api/v1/gam/titles/{catan.id}/my-rating")).status_code == 204
        body = (await c.get(f"/api/v1/gam/titles/{catan.id}")).json()
        assert body["my_rating"] is None and body["rating"]["count"] == 0
        r = await c.put(f"/api/v1/gam/titles/{catan.id}/my-rating", json={"stars": 6})
        assert r.status_code == 422
    async with client(dave) as c:
        body = (await c.get(f"/api/v1/gam/titles/{catan.id}")).json()
        assert body["can_rate"] is False
        r = await c.put(f"/api/v1/gam/titles/{catan.id}/my-rating", json={"stars": 4})
        assert r.status_code == 400 and r.json()["code"] == "GAM_RATING_NOT_PLAYED"


async def test_avg_needs_three(table) -> None:  # type: ignore[no-untyped-def]
    """S16-AC-05：2 人时没有平均分、分布有数；3 人时有平均分；列表项同步。"""
    people, catan, _, _ = table
    await _rate(people["alice"], catan.id, 4)
    await _rate(people["bob"], catan.id, 5)
    s = await _summary(catan.id)
    assert (s.avg, s.count, s.dist) == (None, 2, [0, 0, 0, 1, 1])
    await _rate(people["carol"], catan.id, 3)
    s = await _summary(catan.id)
    assert (s.avg, s.count) == (4.0, 3)
    async with client(None) as c:
        (row,) = [t for t in (await c.get("/api/v1/gam/titles")).json() if t["id"] == str(catan.id)]
    assert (row["rating_avg"], row["rating_count"]) == (4.0, 3)


async def test_rate_prompt(table) -> None:  # type: ignore[no-untyped-def]
    """S16-AC-06：结账后候选只含最近 12 小时内结束的本人会话里在桌过、未评分的作品。"""
    people, catan, _, sess = table
    alice = people["alice"]
    assert (await _prompt(alice)).titles == []  # 还在桌
    advance(60)
    seat = next(x for x in sess.seats if x.user_id == alice.user_id)
    co = await _start([seat.id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    p = await _prompt(alice)
    assert p.table_session_id == sess.id and [t.name for t in p.titles] == ["卡坦"]
    async with client(alice) as c:
        body = (await c.get("/api/v1/gam/me/rate-prompt")).json()
        assert [t["name"] for t in body["titles"]] == ["卡坦"]
    # S28d-AC-04：询问时限设为 0 时不询问
    async with UnitOfWork() as s:
        await gam_settings.put_settings(s, GamSettings(rate_prompt_hours=0), actor=MANAGER)
    assert (await _prompt(alice)).titles == []
    async with UnitOfWork() as s:
        await gam_settings.put_settings(s, GamSettings(), actor=MANAGER)
    assert [t.name for t in (await _prompt(alice)).titles] == ["卡坦"]
    await _rate(alice, catan.id, 5)
    assert (await _prompt(alice)).titles == []
    await _rate(people["bob"], catan.id, 5)  # 别人打分不影响
    advance(13 * 60)
    assert (await _prompt(alice)).table_session_id is None


async def test_user_deleted(table) -> None:  # type: ignore[no-untyped-def]
    """S16-AC-07：注销删除本人评分，汇总随之变化。"""
    people, catan, _, sess = table
    alice = people["alice"]
    for n, stars in (("alice", 1), ("bob", 5), ("carol", 5)):
        await _rate(people[n], catan.id, stars)
    assert (await _summary(catan.id)).avg == 3.7
    advance(30)
    seat = next(x for x in sess.seats if x.user_id == alice.user_id)
    co = await _start([seat.id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=alice) == []
    await drain()
    s = await _summary(catan.id)
    assert (s.count, s.avg) == (2, None)
