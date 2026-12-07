"""在店状态（S10b-AC-02）：状态优先级、在桌桌游、空桌数、不含玩家信息；S14h-AC-14 匿名在桌人数。"""

from datetime import timedelta

from app.core import clock
from app.core.db import UnitOfWork
from app.gam import service
from app.gam.schemas import PlaceIn
from app.ses.service import reservation_links
from app.str import service as str_service
from app.str.schemas import LayoutElementIn, LayoutIn, TableServiceIn
from tests.gam.helpers import make_copy, make_world
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, make_tables, register
from tests.str.helpers import ACTOR


async def test_floor_states(monkeypatch):  # type: ignore[no-untyped-def]
    tables = await make_tables("T001", "T002", "T003", "T004")
    ids = tables.ids
    w = await make_world()
    _, _, copy = await make_copy(w, "卡坦岛")
    await register(ids["T001"], count=3)
    await register(ids["T004"])
    async with UnitOfWork() as s:
        await service.place(s, copy.id, PlaceIn(table_id=ids["T001"]), actor=CLERK)
        t2 = await str_service.get_table(s, ids["T002"])
        await str_service.set_table_service(
            s,
            ids["T002"],
            TableServiceIn(service_status="MAINTENANCE", reason="坏了", version=t2.version),
            actor=ACTOR,
        )
        await str_service.save_layout(
            s,
            LayoutIn(
                version=0,
                elements=[LayoutElementIn(kind="TABLE", ref_id=ids["T001"], x=1, y=1, w=4, h=3)],
            ),
            actor=ACTOR,
        )

    async def held(_s):  # type: ignore[no-untyped-def]
        info = reservation_links.HeldInfo(
            reservation_id=ids["T001"], start_at=T0 + timedelta(hours=1), party_size=2
        )
        return {ids["T003"]: info, ids["T004"]: info}

    monkeypatch.setattr(reservation_links._links, "held", held)
    async with client(None) as c:
        r = await c.get("/api/v1/gam/floor")
    assert r.status_code == 200, r.text
    body = r.json()
    status = {t["code"]: t["status"] for t in body["tables"]}
    # 停用 > 使用中 > 已预留 > 空闲；T004 既有会话又有预留 → 使用中
    assert status == {"T001": "BUSY", "T002": "OFF", "T003": "HELD", "T004": "BUSY"}
    games = {t["code"]: t["games"] for t in body["tables"]}
    assert games["T001"] == ["卡坦岛"] and games["T004"] == []
    assert (body["free"], body["total"]) == (0, 3)
    assert len(body["elements"]) == 1 and body["cols"] == 40
    # S14b-AC-04：带楼层；元素带楼层、形状、旋转
    assert body["floors"] == [{"code": "1F", "name": "一楼"}]
    assert {k: body["elements"][0][k] for k in ("floor", "rotation")} == {
        "floor": "1F",
        "rotation": 0,
    }
    assert "shape" in body["elements"][0]
    assert body["store"]["name"] == "测试店"
    # S14h-AC-14：只有匿名在桌人数；不在用的桌是 0
    people = {t["code"]: t["people"] for t in body["tables"]}
    assert people == {"T001": 3, "T002": 0, "T003": 0, "T004": 2}
    # 不含玩家信息
    text = r.text
    for word in ("nickname", "user", "seat", "party_size", "started_at"):
        assert word not in text


async def test_open_now():
    await make_tables("T001")  # HOURS：周五、周六 12:00~次日 02:00；T0 = 周六 18:00
    async with UnitOfWork() as s:
        out = await service.floor(s)
    assert out.store.open_today and out.store.open_now and out.free == 1
    clock.set_clock(clock.FrozenClock(T0 + timedelta(hours=9)))  # 周日 03:00，算周六营业日，已打烊
    async with UnitOfWork() as s:
        out = await service.floor(s)
    assert out.store.open_today and not out.store.open_now
