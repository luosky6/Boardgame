"""S9a 埋点：S9a-AC-08、09。"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.dat.models import AnalyticsDaily, AnalyticsEvent
from app.dat.service import tracking
from tests.iam.helpers import make_staff
from tests.plt.helpers import client, count
from tests.ses.helpers import T0, customer, make_tables


def ev(name: str = "page_view", **kw):  # type: ignore[no-untyped-def]
    return {
        "id": str(kw.pop("id", uuid.uuid4())),
        "event_name": name,
        "occurred_at": kw.pop("at", T0).isoformat(),
        "client_id": "c1",
        "app": "miniapp-customer",
        "page_id": "C-01",
        "entry": "direct",
        **kw,
    }


async def test_track_validation_dedupe_and_skew():
    """S9a-AC-08。"""
    await make_tables()
    u = await customer("u1")
    dup = uuid.uuid4()
    batch = [
        ev(id=dup),
        ev(id=dup),
        ev("game_detail_view", props={"title_id": str(uuid.uuid4()), "from": "list"}),
        ev("unknown_event"),
        ev("game_search", props={"phone": "13800000000"}),
        ev("game_search", props={"Bad-Key": 1}),
        ev("game_search", props={"k": "x" * 65}),
        ev(app="other"),
        ev(at=T0 - timedelta(days=10)),
    ]
    async with client(u) as c:
        r = await c.post("/api/v1/dat/track", json={"events": batch})
    assert r.status_code == 200 and r.json() == {"accepted": 4, "dropped": 5}
    async with client(None) as c:  # 不登录也能上报；重复 id 再发一次不新增
        r = await c.post("/api/v1/dat/track", json={"events": [ev(id=dup), ev()]})
    assert r.json() == {"accepted": 2, "dropped": 0}
    assert await count(AnalyticsEvent) == 4
    async with UnitOfWork() as s:
        rows = list(await s.scalars(select(AnalyticsEvent)))
    skewed = [x for x in rows if x.clock_skewed]
    assert len(skewed) == 1 and skewed[0].occurred_at == T0
    assert {x.user_id for x in rows} == {u.user_id, None}
    async with client(None) as c:
        too_many = await c.post("/api/v1/dat/track", json={"events": [ev()] * 51})
    assert too_many.status_code == 422


async def test_rollup_purge_and_summary():
    """S9a-AC-09。"""
    await make_tables()
    _, mgr = await make_staff("m", role="manager")
    # 12-05 上报 3 条（两个设备），第二天汇总
    async with UnitOfWork() as s:
        await tracking.track(
            s,
            tracking.TrackIn(events=[ev(), ev(client_id="c2"), ev("scan_open", page_id=None)]),
            principal=None,
        )
    async with UnitOfWork() as s:
        assert await tracking.rollup(s) == 0  # 今天还没结束
    clock.set_clock(clock.FrozenClock(T0 + timedelta(days=1)))
    async with UnitOfWork() as s:
        await tracking.track(s, tracking.TrackIn(events=[ev()]), principal=None)
        assert await tracking.rollup(s) == 1
    async with UnitOfWork() as s:
        assert await tracking.rollup(s) == 0  # 重跑不重复
        daily = {
            (d.event_name, d.page_id): (d.events, d.clients)
            for d in await s.scalars(select(AnalyticsDaily))
        }
    assert daily == {("page_view", "C-01"): (2, 2), ("scan_open", ""): (1, 1)}
    async with client(mgr) as c:
        r = await c.get(
            "/api/v1/dat/analytics", params={"start": "2026-12-05", "end": "2026-12-06"}
        )
    body = r.json()
    assert body["total_events"] == 4
    assert body["rows"][0] == {
        "app": "miniapp-customer",
        "event_name": "page_view",
        "page_id": "C-01",
        "events": 3,
        "clients": 3,
    }
    # 保留 13 个月：14 个月后清理已汇总的 12-05，未汇总的 12-06 保留
    clock.set_clock(clock.FrozenClock(T0 + timedelta(days=14 * 30)))
    async with UnitOfWork() as s:
        assert await tracking.purge(s) == 3
    async with UnitOfWork() as s:
        left = list(await s.scalars(select(AnalyticsEvent.business_day)))
    assert left == [date(2026, 12, 6)]
    assert await count(AnalyticsDaily) == 2
