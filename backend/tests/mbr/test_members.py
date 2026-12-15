"""S5b 会员卡：学生资格、购买开通与续费、计费时的会员权益（S5b-AC-01~08、13）。"""

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select

from app.core import clock
from app.core.db import UnitOfWork
from app.mbr.models import EntitlementRedemption, Membership
from app.mbr.service import memberships, products, students
from app.txn.schemas import HolidayItem, HolidaysIn
from app.txn.service import benefits, orders, pay, pricing, sales
from app.txn.service.benefits import MemberPricing
from tests.mbr.helpers import buy, cfg, make_product, quote, reds
from tests.plt.helpers import client, count
from tests.ses.helpers import customer, error
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback

DAY = date(2026, 12, 5)  # T0 所属营业日（周六，HOLIDAY）


async def _redemptions() -> int:
    async with UnitOfWork() as s:
        return (
            await s.execute(select(func.count()).select_from(EntitlementRedemption))
        ).scalar_one()


async def _panel(user):  # type: ignore[no-untyped-def]
    from app.mbr.service import panel

    async with UnitOfWork() as s:
        return await panel.member_panel(s, user.user_id)


async def test_student_card_requires_verification():
    """S5b-AC-01：没有学生资格 409；核验后能买；资格过期后不能再买，已买的卡仍有效。"""
    await setup_pricing()
    alice = await customer("alice")
    p = await make_product("STU", cfg(holiday="FREE", requires_student=True, valid_days=60))
    e = await error(buy(alice, p.id))
    assert e.code == "MBR_STUDENT_REQUIRED"
    async with UnitOfWork() as s:
        st = await students.verify(s, alice.user_id, DAY + timedelta(days=10), actor=CASHIER)
    assert st.valid and st.valid_to == DAY + timedelta(days=10)
    async with UnitOfWork() as s:
        bad = await error(students.verify(s, alice.user_id, DAY - timedelta(days=1), actor=CASHIER))
    assert bad.code == "MBR_STUDENT_VALID_TO"
    assert (await buy(alice, p.id)).status == "PAID"
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=11)))
    assert (await error(buy(alice, p.id))).code == "MBR_STUDENT_REQUIRED"
    panel = await _panel(alice)
    assert not panel.student.valid
    assert [m.state for m in panel.memberships] == ["VALID"]
    async with UnitOfWork() as s:
        assert len(await memberships.benefits_for(s, alice.user_id, DAY + timedelta(days=11))) == 1
    # 撤销
    async with UnitOfWork() as s:
        await students.revoke(s, st.id, "核验有误", actor=CASHIER)
        assert (await students.status(s, alice.user_id, DAY)).id is None


async def test_purchase_activates_once_and_renews():
    """S5b-AC-02：线上支付回调重放只开通一张；同产品再买从旧卡到期次日开始。"""
    t = await setup_pricing()
    alice = await customer("alice")
    p = await make_product("M1", cfg(holiday="FREE", valid_days=30), price=9900)
    async with UnitOfWork() as s:
        order = await sales.create_membership_order(s, p.id, user_id=None, actor=alice)
    assert (order.total_fen, order.bill_to_user_id, order.lines[0].kind) == (
        9900,
        alice.user_id,
        "MEMBERSHIP",
    )
    assert order.lines[0].description == "会员卡：卡M1"
    assert (order.lines[0].desc_code, order.lines[0].desc_params) == (
        "MEMBERSHIP_CARD",
        {"plan": "卡M1"},
    )
    async with UnitOfWork() as s:
        init = await pay.initiate(s, order.pay_code, user=alice)
    for _ in range(3):
        assert await _callback(init.payment_id, 9900)
    assert await count(Membership) == 1
    panel = await _panel(alice)
    m = panel.memberships[0]
    assert (m.valid_from_day, m.valid_to_day, m.state) == (DAY, DAY + timedelta(days=29), "VALID")
    await buy(alice, p.id)
    panel = await _panel(alice)
    days = sorted((x.valid_from_day, x.valid_to_day) for x in panel.memberships)
    assert days[1] == (DAY + timedelta(days=30), DAY + timedelta(days=59))
    assert panel.memberships[0].state in ("VALID", "NOT_STARTED")
    # 别人看不到这张会员卡订单
    bob = await customer("bob")
    async with UnitOfWork() as s:
        assert (await error(pay.pay_view(s, order.pay_code, user=bob))).code == (
            "TXN_ORDER_NOT_FOUND"
        )
    # 停售后不能买
    async with UnitOfWork() as s:
        from app.mbr.schemas import ProductUpdate

        await products.update_product(
            s,
            p.id,
            ProductUpdate(name=p.name, price_fen=9900, status="OFF_SALE", version=p.version),
            actor=MANAGER,
        )
    assert (await error(buy(alice, p.id))).code == "MBR_PRODUCT_OFF_SALE"
    del t


async def test_free_on_workday_only():
    """S5b-AC-03：工作日免时长费；周末节假日不适用。免费的报价直接付清并写核销。"""
    t = await setup_pricing()
    alice = await customer("alice")
    p = await make_product("WD", cfg(workday="FREE", holiday="NONE"))
    await buy(alice, p.id)
    weekend = await quote(item(t.ids["T001"], 100, alice.user_id))
    assert (reds(weekend), weekend.total_fen) == ([], 2000)
    async with UnitOfWork() as s:
        await pricing.replace_holidays(
            s,
            HolidaysIn(year=2026, items=[HolidayItem(day=DAY, day_type="WORKDAY")]),
            actor=MANAGER,
        )
    workday = await quote(item(t.ids["T001"], 100, alice.user_id))
    seat_fee = workday.lines[0].amount_fen
    assert reds(workday) == [seat_fee] and workday.total_fen == 0
    assert workday.status == "PAID"
    assert await _redemptions() == 1


async def test_best_card_wins():
    """S5b-AC-04：8 折卡和免费卡同时有效时选免费卡；访客没有会员价。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await buy(alice, (await make_product("D8", cfg(holiday=("DISCOUNT", 80)))).id)
    out = await quote(item(t.ids["T001"], 100, alice.user_id), item(t.ids["T001"], 100))
    assert reds(out) == [400] and out.total_fen == 3600
    await buy(alice, (await make_product("F", cfg(holiday="FREE"))).id)
    out = await quote(item(t.ids["T001"], 100, alice.user_id))
    assert reds(out) == [2000] and "卡F" in out.lines[1].description
    red = out.lines[1]
    assert (red.desc_code, red.desc_params["plan"]) == ("MEMBER_PRICE", "卡F")
    assert red.description == f"{red.desc_params['label']} 会员优惠（卡F）"


async def test_daily_limit_counts_paid_only():
    """S5b-AC-05：每日限 1 次；取消的报价不占次数；付清后同一营业日再结账为原价。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await buy(alice, (await make_product("L", cfg(holiday=("DISCOUNT", 50), daily_limit=1))).id)
    first = await quote(item(t.ids["T001"], 100, alice.user_id))
    assert reds(first) == [1000]
    async with UnitOfWork() as s:
        await orders.void_order(s, first.id, actor=CASHIER, reason="取消结账")
    # 一张订单里两个玩家都绑了 alice：只有第一个用上
    second = await quote(
        item(t.ids["T001"], 100, alice.user_id), item(t.ids["T001"], 100, alice.user_id)
    )
    assert reds(second) == [1000]
    assert await _redemptions() == 0
    from tests.mbr.helpers import pay_offline

    await pay_offline(second.id, second.due_fen)
    assert await _redemptions() == 1
    third = await quote(item(t.ids["T001"], 100, alice.user_id))
    assert reds(third) == []


async def test_overtime_inclusion():
    """S5b-AC-06：不含加班的卡只优惠正常时长；含加班的全免。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    await buy(alice, (await make_product("N", cfg(holiday="FREE"))).id)
    await buy(bob, (await make_product("O", cfg(holiday="FREE", include_overtime=True))).id)
    # 打烊 02:00（UTC 18:00）；从 17:00 到 19:00：正常 60 分钟 + 加班 60 分钟（每小时 3000）
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=9)))
    out = await quote(
        item(t.ids["T001"], 120, alice.user_id), item(t.ids["T001"], 120, bob.user_id)
    )
    assert [x.amount_fen for x in out.lines if x.kind == "SEAT_TIME"] == [4200, 4200]
    assert reds(out) == [1200, 4200]
    assert out.total_fen == 3000


async def test_benefit_version_frozen_at_purchase():
    """S5b-AC-07（AC-08）：已买的卡按购买时的权益版本；之后买的按新版本。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    p = await make_product("V", cfg(holiday=("DISCOUNT", 50)))
    await buy(alice, p.id)
    async with UnitOfWork() as s:
        p2 = await products.add_benefit_version(s, p.id, cfg(holiday="FREE"), actor=MANAGER)
        assert len(await products.list_benefit_versions(s, p.id)) == 2
    assert p2.current_version_no == 2
    await buy(bob, p.id)
    out = await quote(
        item(t.ids["T001"], 100, alice.user_id), item(t.ids["T001"], 100, bob.user_id)
    )
    assert reds(out) == [1000, 2000]


async def test_expired_or_suspended_card_not_applied():
    """S5b-AC-08：到期或停用的卡不再适用；恢复后又适用。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    await buy(alice, (await make_product("D1", cfg(holiday="FREE", valid_days=1))).id)
    await buy(bob, (await make_product("D30", cfg(holiday="FREE"))).id)
    bob_card = (await _panel(bob)).memberships[0].id
    async with UnitOfWork() as s:
        await memberships.suspend(s, bob_card, "顾客挂失", actor=MANAGER)
        assert (await error(memberships.suspend(s, bob_card, "x", actor=MANAGER))).code == (
            "MBR_MEMBERSHIP_STATE"
        )
    out = await quote(item(t.ids["T001"], 100, bob.user_id))
    assert reds(out) == []
    async with UnitOfWork() as s:
        await memberships.resume(s, bob_card, "找回", actor=MANAGER)
    assert reds(await quote(item(t.ids["T001"], 100, bob.user_id))) == [2000]
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=7)))  # 下一个周六
    out = await quote(item(t.ids["T001"], 100, alice.user_id))
    assert reds(out) == []
    assert (await _panel(alice)).memberships == []  # 默认不列出已到期的


async def test_payer_mode():
    """S5b-AC-13：会员价按付款人算：付款人本人用免费卡，访客用可替别人用的 8 折卡。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await buy(
        alice, (await make_product("D", cfg(holiday=("DISCOUNT", 80), discount_for_others=True))).id
    )
    await buy(alice, (await make_product("F", cfg(holiday="FREE", discount_for_others=True))).id)
    seats = (item(t.ids["T001"], 100, alice.user_id), item(t.ids["T001"], 100))
    # 默认 SEAT_USER：访客没有会员价，付款人参数被忽略
    assert reds(await quote(*seats, payer=alice.user_id)) == [2000]
    async with UnitOfWork() as s:
        await benefits.put_member_pricing(s, MemberPricing(identity="PAYER"), actor=MANAGER)
    out = await quote(*seats, payer=alice.user_id)
    assert reds(out) == [2000, 400]
    assert out.lines[3].snapshot["for_others"] is True
    # 没扫付款人时按玩家本人
    assert reds(await quote(*seats)) == [2000]


async def test_http_member_flow():
    """HTTP：C-12 看产品 → 下单 → C-11 看会员卡；店员扫码查顾客面板、核验学生。"""
    await setup_pricing()
    alice = await customer("alice")
    p = await make_product("H", cfg(holiday="FREE"), price=0)
    async with client(alice) as c:
        r = await c.get("/api/v1/mbr/products")
        assert [x["code"] for x in r.json()] == ["H"]
        r = await c.post(
            "/api/v1/txn/membership-orders",
            json={"product_id": str(p.id)},
            headers={"Idempotency-Key": "m1"},
        )
        assert r.status_code == 201 and r.json()["status"] == "PAID"
        r = await c.post(
            "/api/v1/txn/membership-orders",
            json={"product_id": str(p.id), "user_id": str(uuid.uuid4())},
            headers={"Idempotency-Key": "m2"},
        )
        assert r.status_code == 403
        r = await c.get("/api/v1/mbr/me")
        assert r.json()["memberships"][0]["product_name"] == "卡H"
    from tests.ses.helpers import identity_code

    code = await identity_code(alice)
    async with client(CASHIER) as c:
        r = await c.post("/api/v1/mbr/customers/lookup", json={"text": code})
        assert r.status_code == 200 and r.json()["student"]["valid"] is False
        r = await c.post(
            "/api/v1/mbr/students/verify",
            json={"user_id": str(alice.user_id), "valid_to": "2027-08-31"},
            headers={"Idempotency-Key": "s1"},
        )
        assert r.status_code == 200 and r.json()["valid"] is True
        r = await c.get("/api/v1/mbr/admin/products")
        assert r.status_code == 403
