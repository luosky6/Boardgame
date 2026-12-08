"""S9a 店铺状况：S9a-AC-01~07。"""

from datetime import timedelta

from app.core import clock
from app.core.db import UnitOfWork
from app.dat.metrics import CODES
from app.dat.models import MetricDefinition
from app.dat.service import definitions, overview
from app.gam import service as gam
from app.gam.schemas import PlaceIn, ReshelveIn
from app.ses import service as ses
from app.ses.schemas import BindIn, CorrectStartIn, RemoveIn, UnbindIn
from app.txn.service import reports
from tests.gam.helpers import make_copy, make_world
from tests.iam.helpers import make_staff
from tests.plt.helpers import client, count
from tests.ses.helpers import CLERK, T0, advance, customer, error, identity_code, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import setup_pricing

DAY = "2026-12-05"


async def _overview(first: str = DAY, last: str = DAY, idle: int = 30):  # type: ignore[no-untyped-def]
    from datetime import date

    async with UnitOfWork() as s:
        return await overview.overview(s, date.fromisoformat(first), date.fromisoformat(last), idle)


async def test_definitions_idempotent_and_cover_overview():
    """S9a-AC-01。"""
    async with UnitOfWork() as s:
        assert await definitions.ensure_definitions(s) == len(CODES)
    async with UnitOfWork() as s:
        assert await definitions.ensure_definitions(s) == 0
        defs = await definitions.list_definitions(s)
    assert await count(MetricDefinition) == len(CODES)
    assert all(d.current for d in defs)
    # 店铺状况返回的字段都在字典里（money.report 是 TXN 日报原样，不算）
    await setup_pricing()
    ov = await _overview()
    used = (
        set(ov.current.traffic.model_dump()) - {"daily_visits"}
        | set(ov.current.games.model_dump()) - {"available_copies", "idle_days"}
        | set(ov.current.quality.model_dump()) - {"table_sessions"}
        | set(ov.current.money.model_dump()) - {"report"}
    )
    assert used - {"idle_count"} <= CODES  # idle_count 属于 idle_copies 指标
    async with UnitOfWork() as s:
        live = await overview.live(s)
    assert {k for k in live.model_dump() if k.startswith("live_")} <= CODES


async def test_traffic_quality_and_previous_period():
    """S9a-AC-02、03、04、05：玩家口径、利用率、新客、营收与上期对比。"""
    t = await setup_pricing()
    u1, u2 = await customer("u1"), await customer("u2")
    # 前一天（营业日 12-04）：u1 来过 1 小时并付清
    clock.set_clock(clock.FrozenClock(T0 - timedelta(hours=23)))
    prev = await register(t.ids["T001"], 1, [await identity_code(u1)])
    advance(60)
    co = await _start([prev.seats[0].id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    clock.set_clock(clock.FrozenClock(T0))
    # 今天：T001 三人（u1 绑定、一人绑 u2 后解绑、一人登记错移除）；T002 一位访客改早 30 分钟
    s1 = await register(t.ids["T001"], 3, [await identity_code(u1)])
    a = next(x.id for x in s1.seats if x.user_id == u1.user_id)
    b, c = [x.id for x in s1.seats if x.id != a]
    s2 = await register(t.ids["T002"], 1)
    d = s2.seats[0].id
    async with UnitOfWork() as s:
        await ses.bind_by_staff(s, b, BindIn(identity_code=await identity_code(u2)), actor=CLERK)
    async with UnitOfWork() as s:
        await ses.unbind(s, b, UnbindIn(reason="绑错了"), actor=CLERK)
        await ses.remove_seats(s, RemoveIn(seat_ids=[c], reason="登记错"), actor=CLERK)
        await ses.correct_start(
            s,
            CorrectStartIn(seat_ids=[d], started_at=T0 - timedelta(minutes=30), reason="补登"),
            actor=CLERK,
        )
    advance(120)
    co = await _start([a])
    await _cash(co.order.id, co.order.total_fen)
    await drain()

    ov = await _overview()
    tr, q = ov.current.traffic, ov.current.quality
    assert (tr.visits, tr.customers, tr.new_customers) == (3, 2, 1)
    assert tr.bind_rate == round(2 / 3, 4) and tr.member_share == 0
    assert (tr.stay_avg_minutes, tr.stay_median_minutes) == (130, 120)
    assert (q.correction_rate, q.provisional_seats) == (round(1 / 3, 4), 2)
    assert q.placement_coverage == 0 and q.table_sessions == 2
    # 营业 12:00~02:00（14 小时）× 2 张 4 人桌；两桌各锁 2 小时
    assert tr.open_hours == 28
    assert tr.table_util == round(4 / 28, 4)
    assert tr.seat_util == round(6.5 / (14 * 8), 4)
    assert tr.avg_concurrent == round(6.5 / 4, 4)
    pts = {p.at: p.value for p in tr.curve or []}
    assert pts[T0 - timedelta(minutes=30)] == 1 and pts[T0] == 3
    assert pts[T0 + timedelta(minutes=105)] == 3 and pts[T0 + timedelta(minutes=120)] == 0
    assert [x.count for x in tr.daily_visits] == [3]
    # 上一期（12-04）：u1 第一次来，算新客
    pv = ov.previous.traffic
    assert (pv.visits, pv.customers, pv.new_customers) == (1, 1, 1) and pv.curve is not None
    # 营收直接取 TXN 日报
    async with UnitOfWork() as s:
        rep = await reports.daily(s, T0.date(), T0.date())
    assert ov.current.money.report == rep.total and ov.current.money.report.revenue_fen > 0
    # 按小时（S16 后台定稿 M-01）：口径同日报、没有会员卡摊销时各小时加起来等于当天经营收入；
    # 付清在 T0 + 2 小时，落在那一小时；营业日从 06:00（日切点）开始、跨午夜共 24 格
    hourly = ov.current.money.revenue_hourly or []
    assert len(hourly) == 24 and hourly[0].hour == 6 and hourly[-1].hour == 5
    assert sum(h.revenue_fen for h in hourly) == rep.total.revenue_fen
    paid = next(
        h
        for h in hourly
        if h.start_at <= T0 + timedelta(minutes=120) < h.start_at + timedelta(hours=1)
    )
    assert paid.revenue_fen == rep.total.revenue_fen
    # 多日区间不给曲线
    multi = await _overview("2026-12-04", DAY)
    assert multi.current.traffic.curve is None and multi.current.money.revenue_hourly is None
    assert [x.count for x in multi.current.traffic.daily_visits] == [1, 3]
    assert multi.current.traffic.new_customers == 2


async def test_games_block():
    """S9a-AC-06。"""
    t = await setup_pricing()
    w = await make_world()
    cat, _, a = await make_copy(w, "卡坦")
    _, _, b = await make_copy(w, "阿瓦隆")
    _, _, idle = await make_copy(w, "璀璨宝石")
    await register(t.ids["T001"])
    await register(t.ids["T002"])
    async with UnitOfWork() as s:
        await gam.place(s, a.id, PlaceIn(table_id=t.ids["T001"]), actor=CLERK)
        await gam.place(s, b.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    advance(30)
    # 卡坦挪到 T002 再挪回（算 3 次）；修正桌号不算
    async with UnitOfWork() as s:
        await gam.place(s, a.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    async with UnitOfWork() as s:
        await gam.place(s, a.id, PlaceIn(table_id=t.ids["T001"], correct=True), actor=CLERK)
    async with UnitOfWork() as s:
        await gam.place(s, a.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    advance(30)
    async with UnitOfWork() as s:
        await gam.reshelve(s, ReshelveIn(copy_ids=[b.id]), actor=CLERK)
    ov = await _overview()
    g = ov.current.games
    assert g.placements == 4 and g.available_copies == 3
    assert g.turnover == round(4 / 3, 4)
    assert [(r.name, r.placements) for r in g.top_titles] == [("卡坦", 3), ("阿瓦隆", 1)]
    assert g.top_titles[0].title_id == cat.id
    assert (g.idle_count, [c.code for c in g.idle_copies]) == (1, [idle.code])
    assert ov.current.quality.placement_coverage == 1
    # 7 天口径同样；不支持的天数报错
    assert (await _overview(idle=7)).current.games.idle_count == 1
    assert (await error(_overview(idle=10))).code == "DAT_IDLE_DAYS"


async def test_range_and_permissions():
    """S9a-AC-07。"""
    await setup_pricing()
    assert (await error(_overview("2026-12-05", "2026-12-04"))).code == "DAT_RANGE"
    assert (await error(_overview("2026-10-01", DAY))).code == "DAT_RANGE"
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    params = {"start": DAY, "end": DAY}
    async with client(staff) as c:
        assert (await c.get("/api/v1/dat/overview", params=params)).status_code == 403
        assert (await c.get("/api/v1/dat/overview/live")).status_code == 403
    async with client(mgr) as c:
        r = await c.get("/api/v1/dat/overview", params=params)
        assert r.status_code == 200 and r.json()["previous"]["start"] == "2026-12-04"
        live = (await c.get("/api/v1/dat/overview/live")).json()
        assert live["by_state"] == {"FREE": 2} and live["live_billing"] == 0
        assert (await c.get("/api/v1/dat/metrics")).status_code == 200


async def test_seat_spanning_business_days():
    """前一个营业日开始、一直计时到今天的玩家：不算今天的人次，但计入今天的利用率和曲线。"""
    t = await setup_pricing()
    clock.set_clock(clock.FrozenClock(T0 - timedelta(hours=23)))  # 营业日 12-04 19:00
    await register(t.ids["T001"], 1)
    clock.set_clock(clock.FrozenClock(T0 + timedelta(minutes=60)))
    ov = await _overview()
    tr = ov.current.traffic
    assert tr.visits == 0 and tr.stay_avg_minutes is None
    pts = {p.at: p.value for p in tr.curve or []}
    assert pts[T0] == 1 and max(pts) <= clock.now()  # 不画未来
    assert tr.seat_util is not None and tr.seat_util > 0
    assert tr.avg_concurrent == 1
