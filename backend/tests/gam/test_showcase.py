"""S16 桌游库首页：到店状态、即将到店、最新到店、首页展示策略（S16-AC-01~03）。"""

import uuid
from datetime import date, timedelta

import pytest

from app.core import clock
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service
from app.gam.models import TitleRating, Wishlist
from app.gam.schemas import CopyIn, EditionIn, MatchIn, ShowcaseSettings, TitleUpdate
from app.gam.service import matches, showcase
from tests.gam.helpers import MANAGER, make_copy, make_world, title_in
from tests.gam.test_placements import place
from tests.plt.helpers import client
from tests.ses.helpers import customer, make_tables, register

pytestmark = pytest.mark.asyncio


async def _title(name: str, **kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.create_title(s, title_in(name, **kw), actor=MANAGER)


async def _home():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await showcase.library_home(s)


async def _settings(**kw) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await showcase.put_settings(s, ShowcaseSettings(**kw), actor=MANAGER)


def _today() -> date:
    return clock.now().astimezone(clock.DISPLAY_TZ).date()


async def test_upcoming_hidden_from_customer_list() -> None:
    """S16-AC-01：众筹中（到月）、在路上不进顾客列表；upcoming 在路上在前；店员列表照常。"""
    await make_world()
    cf = await _title(
        "众筹A", arrival_status="CROWDFUNDING", ship_on=date(2027, 3, 15), ship_precision="MONTH"
    )
    cf_day = await _title("众筹B", arrival_status="CROWDFUNDING", ship_on=date(2027, 2, 9))
    cf_none = await _title("众筹C", arrival_status="CROWDFUNDING")
    transit = await _title(
        "在路上", arrival_status="IN_TRANSIT", ship_on=date(2027, 1, 1), ship_precision="DAY"
    )
    await _title("已到店")
    assert (cf.ship_on, cf.ship_precision) == (date(2027, 3, 1), "MONTH")
    assert (cf_day.ship_on, cf_day.ship_precision) == (date(2027, 2, 9), "DAY")
    assert (transit.ship_on, transit.ship_precision) == (None, None)  # 非众筹不留发货时间
    who = await customer("alice")
    async with client(who) as c:
        names = [t["name"] for t in (await c.get("/api/v1/gam/titles")).json()]
        assert names == ["已到店"]
        r = await c.get(f"/api/v1/gam/titles/{cf.id}")
        assert r.status_code == 200 and r.json()["arrival_status"] == "CROWDFUNDING"
        home = (await c.get("/api/v1/gam/library-home")).json()
    assert [t["name"] for t in home["upcoming"]] == ["在路上", "众筹B", "众筹A", "众筹C"]
    assert home["total_titles"] == 1
    async with client(MANAGER) as c:
        assert len((await c.get("/api/v1/gam/titles")).json()) == 5
    assert cf_none.arrival_status == "CROWDFUNDING"


async def test_first_copy_arrives() -> None:
    """S16-AC-02：众筹中的作品登记第一盒 → 已到店、当天到店，进最新到店；改回众筹清空到店日期。"""
    w = await make_world()
    t = await _title("新游", arrival_status="CROWDFUNDING", ship_on=date(2027, 3, 1))
    async with UnitOfWork() as s:
        ed = await service.create_edition(
            s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
        )
        await service.create_copies(
            s, CopyIn(edition_id=ed.id, home_shelf_zone_id=w.shelves["R001-L01"]), actor=MANAGER
        )
        got = await service.get_title(s, t.id)
    assert (got.arrival_status, got.arrived_on, got.ship_on) == ("ARRIVED", _today(), None)
    home = await _home()
    assert [x.name for x in home.new_arrivals] == ["新游"] and home.upcoming == []
    assert home.total_available == 1
    # 已有库存再入库不改到店日期
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=3)))
    async with UnitOfWork() as s:
        await service.create_copies(s, CopyIn(edition_id=ed.id), actor=MANAGER)
        assert (await service.get_title(s, t.id)).arrived_on == _today() - timedelta(days=3)
    # 超出 new_days 不再是最新到店
    await _settings(new_days=2)
    assert (await _home()).new_arrivals == []
    # 改为在路上清空到店日期；改回已到店没填日期记当天
    async with UnitOfWork() as s:
        cur = await service.get_title(s, t.id)
        data = cur.model_dump(include=set(TitleUpdate.model_fields))
        data.update(arrival_status="IN_TRANSIT", arrived_on=cur.arrived_on)
        moved = await service.update_title(s, t.id, TitleUpdate(**data), actor=MANAGER)
        assert (moved.arrival_status, moved.arrived_on) == ("IN_TRANSIT", None)
        data.update(arrival_status="ARRIVED", arrived_on=None, version=moved.version)
        back = await service.update_title(s, t.id, TitleUpdate(**data), actor=MANAGER)
        assert back.arrived_on == _today()


async def test_strategies() -> None:
    """S16-AC-03：游玩次数、人气、评分（≥3 人）、手动；非手动时手动所选排最前。"""
    tables = await make_tables("T001", "T002")
    w = await make_world()
    x, _, x_copy = await make_copy(w, "X游戏")
    y, _, _ = await make_copy(w, "Y游戏")
    z, _, _ = await make_copy(w, "Z游戏")
    cf = await _title("众筹", arrival_status="CROWDFUNDING")
    # X：在桌 1 次；Y：2 局不在桌的对局记录
    await register(tables.ids["T001"], count=1)
    await place(x_copy.id, tables.ids["T001"])
    loner = await customer("loner")
    async with UnitOfWork() as s:
        for _ in range(2):
            await matches.record(s, loner.user_id, MatchIn(title_id=y.id, players=2))  # type: ignore[arg-type]
    async with UnitOfWork() as s:
        for tid in (z.id, z.id, cf.id):
            s.add(
                Wishlist(
                    id=new_id(),
                    store_id=current_store_id(),
                    user_id=uuid.uuid4(),
                    title_id=tid,
                    created_at=clock.now(),
                )
            )
        for tid, stars in ((x.id, 5), (x.id, 4), (y.id, 5), (y.id, 4), (y.id, 3), (z.id, 5)):
            s.add(
                TitleRating(
                    id=new_id(),
                    store_id=current_store_id(),
                    title_id=tid,
                    user_id=uuid.uuid4(),
                    stars=stars,
                    updated_at=clock.now(),
                )
            )

    def names(home) -> list[str]:  # type: ignore[no-untyped-def]
        return [i.title.name for i in home.showcase.items]

    home = await _home()  # 默认 PLAYS
    assert names(home) == ["Y游戏", "X游戏"]
    assert [i.plays for i in home.showcase.items] == [2, 1]
    await _settings(strategy="POPULAR")
    home = await _home()
    assert names(home) == ["Z游戏", "Y游戏", "X游戏"]  # 4、2、1；众筹不算
    assert home.showcase.items[0].wishers == 2
    await _settings(strategy="RATING")
    assert names(await _home()) == ["Y游戏"]  # X、Z 人数不足
    await _settings(strategy="MANUAL", manual_ids=[z.id, cf.id, x.id])
    home = await _home()
    assert names(home) == ["Z游戏", "X游戏"] and all(i.pinned for i in home.showcase.items)
    await _settings(strategy="PLAYS", manual_ids=[z.id], count=2)
    assert names(await _home()) == ["Z游戏", "Y游戏"]
    async with client(MANAGER) as c:
        r = await c.get("/api/v1/gam/showcase-settings")
        assert r.json()["count"] == 2
        r = await c.put(
            "/api/v1/gam/showcase-settings",
            json={"strategy": "RATING", "window_days": 7},
            headers={"Idempotency-Key": "s1"},
        )
        assert r.status_code == 200 and r.json()["window_days"] == 7
        r = await c.put(
            "/api/v1/gam/showcase-settings",
            json={"strategy": "RATING", "window_days": 14},
            headers={"Idempotency-Key": "s2"},
        )
        assert r.status_code == 422


async def test_available_without_showcase() -> None:
    """S50-AC-08：无推荐时只列出真实在架作品，手动推荐恢复后不再补位。"""
    w = await make_world()
    await _settings(strategy="MANUAL", count=2)
    await _title("未到店", arrival_status="IN_TRANSIT")
    assert not (await _home()).available_titles
    first, _, _ = await make_copy(w, "可用甲")
    await make_copy(w, "可用乙")
    await make_copy(w, "可用丙")
    home = await _home()
    assert not home.showcase.items and home.total_available == 3
    assert len(home.available_titles) == 2
    assert all(
        t.available_count > 0 and t.arrival_status == "ARRIVED" for t in home.available_titles
    )
    await _settings(strategy="MANUAL", manual_ids=[first.id])
    home = await _home()
    assert [i.title.id for i in home.showcase.items] == [first.id]
    assert home.available_titles == []
