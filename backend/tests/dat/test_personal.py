"""S9b 个人数据与报告：S9b-AC-01~07。"""

from datetime import UTC, date, datetime, timedelta

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.dat.models import PersonalReport
from app.dat.service import personal
from app.gam import service as gam
from app.gam.schemas import PlaceIn
from app.iam import service as iam
from app.iam.schemas import MeUpdate
from app.ses import service as ses
from app.ses.schemas import BindIn, RemoveIn, UnbindIn
from tests.gam.helpers import MANAGER, make_copy, make_world, title_in
from tests.plt.helpers import client, count
from tests.ses.helpers import CLERK, T0, advance, customer, identity_code, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import setup_pricing


async def _stats(p: Principal):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        assert p.user_id is not None
        return await personal.my_stats(s, p.user_id)


async def _profile(p: Principal, visible: bool, nickname: str | None = None) -> None:
    async with UnitOfWork() as s:
        me = await iam.get_me(s, p)
        await iam.update_me(
            s,
            MeUpdate(nickname=nickname, show_in_companions=visible, version=me.version),
            principal=p,
        )


async def _pay(seat_ids):  # type: ignore[no-untyped-def]
    co = await _start(seat_ids)
    await _cash(co.order.id, co.order.total_fen)
    await drain()


async def test_time_visits_and_slots():
    """S9b-AC-01：被解绑、被移除的不算；还在计时的算到现在。"""
    t = await setup_pricing()
    u1, u3 = await customer("u1"), await customer("u3")
    # 营业日 12-04（周五 19:00 上海）：1 小时并付清
    clock.set_clock(clock.FrozenClock(T0 - timedelta(hours=23)))
    prev = await register(t.ids["T001"], 1, [await identity_code(u1)])
    advance(60)
    await _pay([prev.seats[0].id])
    # 今天（周六 18:00）：a 绑 u1 后解绑改绑 u3；b 绑 u1 后被移除；c 绑 u1 还在计时
    clock.set_clock(clock.FrozenClock(T0))
    s1 = await register(t.ids["T001"], 3, [await identity_code(u1)])
    a = next(x.id for x in s1.seats if x.user_id == u1.user_id)
    b, c = [x.id for x in s1.seats if x.id != a]
    async with UnitOfWork() as s:
        await ses.unbind(s, a, UnbindIn(reason="绑错了"), actor=CLERK)
    async with UnitOfWork() as s:
        await ses.bind_by_staff(s, a, BindIn(identity_code=await identity_code(u3)), actor=CLERK)
        await ses.bind_by_staff(s, b, BindIn(identity_code=await identity_code(u1)), actor=CLERK)
    async with UnitOfWork() as s:
        await ses.remove_seats(s, RemoveIn(seat_ids=[b], reason="登记错"), actor=CLERK)
    async with UnitOfWork() as s:
        await ses.bind_by_staff(s, c, BindIn(identity_code=await identity_code(u1)), actor=CLERK)
    advance(30)

    st = await _stats(u1)
    assert (st.visits, st.visit_days, st.total_minutes) == (2, 2, 90)
    assert st.first_visit == date(2026, 12, 4) and st.playing_now
    assert len(st.months) == 12 and st.months[-1].month == "2026-12"
    assert (st.months[-1].minutes, st.months[-1].visits) == (90, 2)
    assert all(m.visits == 0 for m in st.months[:-1])
    assert {(x.weekday, x.slot) for x in st.slots} == {(4, "EVENING"), (5, "EVENING")}
    assert st.top_slot is not None and st.top_slot.slot == "EVENING"
    # u3 只有改绑后的 a
    st3 = await _stats(u3)
    assert st3.visits == 1 and st3.total_minutes == 30
    # 没有记录的人：空结构
    empty = await _stats(await customer("nobody"))
    assert empty.visits == 0 and empty.first_visit is None and empty.top_slot is None
    assert empty.titles == [] and empty.companions == [] and empty.avg_difficulty is None


async def _table_world():  # type: ignore[no-untyped-def]
    """T002 一桌四人：u4（本人）、A（可见，小王）、B（不可见）、C（可见但注销）。"""
    t = await setup_pricing()
    w = await make_world()
    async with UnitOfWork() as s:
        x = await gam.create_title(
            s, title_in("卡坦", difficulty=3, term_ids=[w.terms["合作"]]), actor=MANAGER
        )
    _, _, cx = await _copy_of(x.id, w)
    _, _, cy = await make_copy(w, "阿瓦隆")
    _, _, cz = await make_copy(w, "璀璨宝石")
    u4, ua, ub, uc = [await customer(n) for n in ("u4", "ua", "ub", "uc")]
    await _profile(ua, True, "小王")
    await _profile(uc, True, "小李")
    codes = [await identity_code(p) for p in (u4, ua, ub, uc)]
    s2 = await register(t.ids["T002"], 4, codes)
    await register(t.ids["T001"], 1)
    seat = {x.user_id: x.id for x in s2.seats}
    async with UnitOfWork() as s:
        await gam.place(s, cx.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    advance(30)
    async with UnitOfWork() as s:  # 登记错桌：T002 上那条结束为修正类
        await gam.place(s, cz.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    async with UnitOfWork() as s:
        await gam.place(s, cz.id, PlaceIn(table_id=t.ids["T001"], correct=True), actor=CLERK)
    advance(30)
    await _pay([seat[u4.user_id], seat[uc.user_id]])
    async with UnitOfWork() as s:  # u4 离开后才上桌
        await gam.place(s, cy.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    async with UnitOfWork() as s:
        await iam.delete_account(s, principal=uc)
    await drain()
    return t, u4, ua, ub, seat


async def _copy_of(title_id, w):  # type: ignore[no-untyped-def]
    from app.gam.schemas import CopyIn, EditionIn

    async with UnitOfWork() as s:
        ed = await gam.create_edition(
            s, EditionIn(title_id=title_id, name="中文版", language="中文"), actor=MANAGER
        )
        (copy,) = await gam.create_copies(
            s, CopyIn(edition_id=ed.id, home_shelf_zone_id=w.shelves["R001-L01"]), actor=MANAGER
        )
    return None, ed, copy


async def test_titles_preferences_and_companions():
    """S9b-AC-02、03。"""
    _, u4, *_ = await _table_world()
    st = await _stats(u4)
    assert [(x.name, x.times) for x in st.titles] == [("卡坦", 1)]
    assert [(m.name, m.count) for m in st.mechanics] == [("合作", 1)]
    assert st.avg_difficulty == 3.0 and not st.playing_now
    assert [(c.nickname, c.times) for c in st.companions] == [("小王", 1)]


async def test_reports_generate_filter_and_delete():
    """S9b-AC-04、05、06。"""
    _, u4, ua, ub, seat = await _table_world()
    # 12 月当月不生成
    async with UnitOfWork() as s:
        assert await personal.generate_due(s) == 0
    clock.set_clock(clock.FrozenClock(datetime(2027, 1, 2, 10, tzinfo=UTC)))
    async with UnitOfWork() as s:
        made = await personal.generate_due(s)
    # u4、A、B 各一份月报 + 年报（C 已注销）
    assert made == 6
    async with UnitOfWork() as s:
        assert await personal.generate_due(s) == 0
    async with UnitOfWork() as s:
        briefs = await personal.list_reports(s, u4.user_id)
        rep = await personal.get_report(s, u4.user_id, "2026-12")
        year = await personal.get_report(s, u4.user_id, "2026")
    assert [(b.period, b.kind) for b in briefs] == [("2026-12", "MONTH"), ("2026", "YEAR")]
    assert rep.stats.visits == 1 and rep.stats.total_minutes == 60
    assert [c.nickname for c in rep.stats.companions] == ["小王"]
    assert len(year.stats.months) == 12 and year.stats.months[-1].visits == 1
    # A 关闭同伴可见后，报告页不再显示
    await _profile(ua, False, "小王")
    async with UnitOfWork() as s:
        rep = await personal.get_report(s, u4.user_id, "2026-12")
    assert rep.stats.companions == []
    # 注销：快照删除，玩家记录不变；之后的任务不再补生成
    async with UnitOfWork() as s:
        await iam.delete_account(s, principal=u4)
    await drain()
    async with UnitOfWork() as s:
        assert await personal.list_reports(s, u4.user_id) == []
        assert len(await ses.user_seats(s, u4.user_id)) == 1
        assert await personal.generate_due(s) == 0
    assert await count(PersonalReport) == 4


async def test_api_only_self():
    """S9b-AC-07。"""
    _, u4, ua, *_ = await _table_world()
    clock.set_clock(clock.FrozenClock(datetime(2027, 1, 2, 10, tzinfo=UTC)))
    async with UnitOfWork() as s:
        await personal.generate_due(s)
    async with client(None) as c:
        assert (await c.get("/api/v1/dat/me/stats")).status_code == 401
    async with client(u4) as c:
        r = await c.get("/api/v1/dat/me/stats")
        assert r.status_code == 200 and r.json()["visits"] == 1
        assert [x["period"] for x in (await c.get("/api/v1/dat/me/reports")).json()] == [
            "2026-12",
            "2026",
        ]
        assert (await c.get("/api/v1/dat/me/reports/2026-12")).status_code == 200
        # user_id 参数被忽略
        r = await c.get("/api/v1/dat/me/stats", params={"user_id": str(ua.user_id)})
        assert r.json()["visits"] == 1
    nobody = await customer("nobody")
    async with client(nobody) as c:
        assert (await c.get("/api/v1/dat/me/reports/2026-12")).status_code == 404
        assert (await c.get("/api/v1/dat/me/reports")).json() == []
