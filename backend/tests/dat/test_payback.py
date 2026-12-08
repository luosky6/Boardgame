"""S17 桌游采购成本、回本与采购建议：S17-AC-01~06。"""

import uuid
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.dat.schemas import PurchaseAdviceSettings
from app.dat.service import payback
from app.gam import service as gam
from app.gam.schemas import CopyPurchaseIn, PlaceIn, ReshelveIn, TitleIn
from app.gam.service import wishlist
from app.plt.models import AuditLog
from tests.gam.helpers import CLERK as GAM_CLERK
from tests.gam.helpers import MANAGER, make_copy, make_world
from tests.gam.test_rentals import give_back, rent
from tests.gam.test_rentals import settings as rental_settings
from tests.iam.helpers import make_staff
from tests.mbr.helpers import pay_offline
from tests.plt.helpers import client
from tests.ses.helpers import T0, advance, customer, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import setup_pricing

A, B = uuid.uuid4(), uuid.uuid4()


def _t(m: int) -> datetime:
    return datetime(2026, 12, 5, 10, 0, tzinfo=UTC) + timedelta(minutes=m)


def test_allocate_time_slices():
    """S17-AC-02：前 1 小时桌上有 A，后 1 小时 A 和 B → A 3/4、B 1/4。"""
    got, rest = payback.allocate(
        12000, (_t(0), _t(120)), [(A, _t(0), _t(120)), (B, _t(60), _t(200))]
    )
    assert got == {A: Fraction(9000), B: Fraction(3000)} and rest == 0


def test_allocate_unattributed_and_outside():
    """S17-AC-03：没有桌游的时段不分摊；计时区间外的在桌不算。"""
    got, rest = payback.allocate(6000, (_t(0), _t(60)), [(A, _t(30), _t(90)), (B, _t(-60), _t(0))])
    assert got == {A: Fraction(3000)} and rest == Fraction(3000)
    assert payback.allocate(0, (_t(0), _t(60)), [(A, _t(0), _t(60))]) == ({}, Fraction(0))


async def _set(ids, **kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await gam.set_purchase(s, CopyPurchaseIn(copy_ids=ids, **kw), actor=MANAGER)


async def _place(copy_id, table_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await gam.place(s, copy_id, PlaceIn(table_id=table_id), actor=GAM_CLERK)


async def _report():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await payback.payback(s)


async def test_purchase_info_set_clear_and_permission():
    """S17-AC-01。"""
    w = await make_world()
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "阿瓦隆")
    out = await _set(
        [c1.id, c2.id],
        purchase_price_fen=19900,
        purchased_on=date(2026, 11, 1),
        purchase_channel="ONLINE",
    )
    assert [o.purchase_price_fen for o in out] == [19900, 19900]
    out = await _set([c2.id], purchase_price_fen=None)  # 只清空采购价，其余不动
    assert out[0].purchase_price_fen is None and out[0].purchase_channel == "ONLINE"
    async with UnitOfWork() as s:
        assert (await gam.get_purchase(s, c1.id)).purchased_on == date(2026, 11, 1)
        n = len(
            (await s.scalars(select(AuditLog).where(AuditLog.action == "gam.copy.purchase"))).all()
        )
    assert n == 3
    _, clerk = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    body = {"copy_ids": [str(c1.id)], "purchase_price_fen": 100}
    async with client(clerk) as c:
        r = await c.put("/api/v1/gam/copies/purchase", json=body, headers={"Idempotency-Key": "p1"})
        assert r.status_code == 403
        assert (await c.get(f"/api/v1/gam/copies/{c1.id}/purchase")).status_code == 403
        assert (await c.get("/api/v1/dat/payback")).status_code == 403  # S17-AC-06
    async with client(mgr) as c:
        r = await c.put("/api/v1/gam/copies/purchase", json=body, headers={"Idempotency-Key": "p1"})
        assert r.status_code == 200 and r.json()[0]["purchase_price_fen"] == 100
        detail = (await c.get(f"/api/v1/gam/copies/{c1.id}")).json()
        assert "purchase_price_fen" not in detail  # 库存详情不带采购信息
        assert (await c.get("/api/v1/dat/payback")).status_code == 200


async def test_payback_end_to_end():
    """S17-AC-02~04：桌费分摊、没付清的不计、租金归属、回本与每次成本、未知采购价。"""
    t = await setup_pricing("T001", "T002", "T003")
    w = await make_world()
    _, _, ca = await make_copy(w, "卡坦")
    _, _, cb = await make_copy(w, "阿瓦隆")
    _, _, cc = await make_copy(w, "璀璨宝石")
    await _set([ca.id], purchase_price_fen=20000)
    await _set([cc.id], purchase_price_fen=0, purchase_channel="GIFT")

    s1 = await register(t.ids["T001"], 1)  # T001：A 全程，B 后一半
    s2 = await register(t.ids["T002"], 1)  # T002：前一半没有桌游，后一半 C
    s3 = await register(t.ids["T003"], 1)  # T003：C 不在这桌，玩家不付钱
    await _place(ca.id, t.ids["T001"])
    advance(60)
    await _place(cb.id, t.ids["T001"])
    await _place(cc.id, t.ids["T002"])
    advance(60)
    seat1, seat2 = s1.seats[0].id, s2.seats[0].id
    co1 = await _start([seat1])
    await _cash(co1.order.id, co1.order.total_fen)
    co2 = await _start([seat2])
    await _cash(co2.order.id, co2.order.total_fen)
    await drain()
    fee1 = co1.order.subtotal_fen
    fee2 = co2.order.subtotal_fen
    assert fee1 > 0 and fee2 > 0 and s3.seats  # s3 没结账，不计
    async with UnitOfWork() as s:
        await gam.reshelve(s, ReshelveIn(copy_ids=[ca.id, cb.id, cc.id]), actor=GAM_CLERK)

    # 租金：卡坦租出 3 天，付清 3000
    await rental_settings(rent_fen_per_day=1000)
    alice = await customer("alice")
    r = await rent(alice, ca.id)
    clock.set_clock(clock.FrozenClock(T0 + timedelta(days=3, hours=1)))
    out = await give_back(r)
    assert out.fee_order_id is not None
    await pay_offline(out.fee_order_id, out.rent_fen)
    await drain()

    rep = await _report()
    items = {i.code: i for t_ in rep.titles for i in t_.items}
    a, b, c = items[ca.code], items[cb.code], items[cc.code]
    assert a.table_fee_fen == round(fee1 * 3 / 4) and b.table_fee_fen == round(fee1 / 4)
    assert c.table_fee_fen == round(fee2 / 2)
    assert rep.unattributed_fee_fen == round(fee2 / 2)
    assert a.rental_fen == out.rent_fen and a.income_fen == a.table_fee_fen + out.rent_fen
    assert a.plays == 1 and a.cost_per_play_fen == 20000
    assert a.payback == round(a.income_fen / 20000, 4)
    assert b.purchase_price_fen is None and b.payback is None and b.cost_per_play_fen is None
    assert c.purchase_price_fen == 0 and c.payback is None and c.cost_per_play_fen == 0
    assert rep.unpriced_copies == 1 and rep.total_cost_fen == 20000


async def test_purchase_advice_thresholds():
    """S17-AC-05：热门补货、新购（即将到店的不进）、闲置处理；改阈值后结果跟着变。"""
    t = await setup_pricing()
    w = await make_world()
    hot, _, h1 = await make_copy(w, "卡坦")
    _, _, idle1 = await make_copy(w, "阿瓦隆")
    async with UnitOfWork() as s:
        missing = await gam.create_title(
            s,
            TitleIn(name="没库存", difficulty=2, min_players=2, max_players=4, duration_min=60),
            actor=MANAGER,
        )
        upcoming = await gam.create_title(
            s,
            TitleIn(
                name="众筹中",
                difficulty=2,
                min_players=2,
                max_players=4,
                duration_min=60,
                arrival_status="CROWDFUNDING",
            ),
            actor=MANAGER,
        )
    await _set([idle1.id], purchase_price_fen=30000, purchased_on=date(2026, 1, 1))
    # 卡坦上桌 3 次；两位顾客想玩没库存的和众筹中的
    for _ in range(3):
        await register(t.ids["T001"], 1)
        await _place(h1.id, t.ids["T001"])
        async with UnitOfWork() as s:
            await gam.reshelve(s, ReshelveIn(copy_ids=[h1.id]), actor=GAM_CLERK)
    for name in ("u1", "u2"):
        p = await customer(name)
        async with UnitOfWork() as s:
            assert p.user_id is not None
            await wishlist.add(s, p.user_id, missing.id)
            await wishlist.add(s, p.user_id, upcoming.id)

    async with UnitOfWork() as s:
        adv = await payback.advice(s)
    assert adv.restock == []  # 3 次 < 8
    assert [b.name for b in adv.buy] == ["没库存"] and adv.buy[0].demand == 2
    assert [i.code for i in adv.idle] == [idle1.code] and adv.idle[0].suggestion == "可出租或下架"

    async with UnitOfWork() as s:
        await payback.put_settings(
            s, PurchaseAdviceSettings(hot_plays_per_copy=3, buy_min_demand=3), actor=MANAGER
        )
    async with UnitOfWork() as s:
        adv = await payback.advice(s)
    assert [r.name for r in adv.restock] == ["卡坦"] and adv.restock[0].plays == 3
    assert adv.buy == []
    assert hot.name == "卡坦"
