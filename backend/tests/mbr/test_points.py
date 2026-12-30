"""S18 积分与徽章（S18-AC-01~09）。"""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core import clock
from app.core.db import UnitOfWork
from app.gam.service import ratings
from app.iam import service as iam
from app.mbr import hooks as _mbr_hooks  # noqa: F401 — 订阅积分相关事件
from app.mbr.models import PointsLedger, PointsLot, PointsRedemption, UserBadge
from app.mbr.schemas import BadgeDef, BadgeSettings, PointsSettings, RewardIn
from app.mbr.service import badges, points
from app.txn.models import Coupon, Payment
from app.txn.schemas import CatalogProductIn, CategoryIn
from app.txn.service import catalog, orders, promotions
from tests.gam.helpers import make_copy, make_world
from tests.gam.test_placements import place
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, advance, customer, error, identity_code, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_coupons import _template
from tests.txn.test_refunds import do_refund

pytestmark = pytest.mark.asyncio


async def rules(**kw: Any) -> None:
    async with UnitOfWork() as s:
        await points.put_settings(s, PointsSettings(**kw), actor=MANAGER)


async def bal(p) -> int:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await points.balance(s, p.user_id)


async def adjust(p, delta: int) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await points.adjust(s, p.user_id, delta, "测试", actor=MANAGER)


async def play_and_pay(table_id, *people, guests: int = 0):  # type: ignore[no-untyped-def]
    """登记 len(people)+guests 位玩家（前几位绑定），玩 60 分钟后一起结账付清。"""
    sess = await register(table_id, len(people) + guests, [await identity_code(p) for p in people])
    advance(60)
    co = await _start([x.id for x in sess.seats])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    return co.order


async def test_spend_points_split_by_bound_users():
    """S18-AC-01：关闭时不发；打开后两位绑定玩家按时长费比例得分，访客不发；重放不重复。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    await play_and_pay(t.ids["T001"], alice, bob, guests=1)
    assert await bal(alice) == 0
    await rules(enabled=True, visit_enabled=False)
    order = await play_and_pay(t.ids["T002"], alice, bob, guests=1)
    assert order.total_fen == 3600
    assert (await bal(alice), await bal(bob)) == (12, 12)
    async with UnitOfWork() as s:
        assert await points.earn_spend(s, order.id) == []
    assert await bal(alice) == 12


async def test_visit_once_per_day_and_rating_cap():
    """S18-AC-02：同一营业日到店只发一次；打分每日最多 3 个作品；改分不再发。"""
    t = await setup_pricing()
    await rules(enabled=True, spend_enabled=False)
    w = await make_world()
    alice = await customer("alice")
    sess = await register(t.ids["T001"], 1, [await identity_code(alice)])
    await drain()
    assert await bal(alice) == 10
    async with UnitOfWork() as s:
        assert not await points.earn_visit(s, alice.user_id, clock.now())
    titles = []
    for name in ("卡坦", "璀璨宝石", "阿瓦隆", "花见小路"):
        title, _, copy = await make_copy(w, name)
        await place(copy.id, t.ids["T001"])
        titles.append(title)
    for title in titles:
        async with UnitOfWork() as s:
            await ratings.rate(s, alice.user_id, title.id, 4)
    async with UnitOfWork() as s:
        await ratings.rate(s, alice.user_id, titles[0].id, 2)  # 改分
    await drain()
    assert await bal(alice) == 10 + 3 * 5
    assert sess.seats


async def _payment(order_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await s.scalar(select(Payment.id).where(Payment.order_id == order_id))


async def test_refund_reverses_down_to_zero():
    """S18-AC-03：部分退款按比例收回；余额不够收到 0。"""
    t = await setup_pricing()
    await rules(enabled=True, visit_enabled=False)
    alice = await customer("alice")
    order = await play_and_pay(t.ids["T001"], alice, guests=1)  # 2400，alice 1200 → 12 分
    assert await bal(alice) == 12
    pid = await _payment(order.id)
    await do_refund(order.id, pid, 1200)
    await drain()
    assert await bal(alice) == 6
    await adjust(alice, -5)
    await do_refund(order.id, pid, 1200)
    await drain()
    assert await bal(alice) == 0
    async with UnitOfWork() as s:
        last = await s.scalar(
            select(PointsLedger)
            .where(PointsLedger.user_id == alice.user_id, PointsLedger.kind == "REVERSE")
            .order_by(PointsLedger.delta.desc())
        )
    assert last is not None and last.delta == -1 and "少扣 5" in (last.note or "")


async def test_referral_once():
    """S18-AC-04：被邀请人首次登录后消费，邀请人得分一次；再次消费不重复。"""
    t = await setup_pricing()
    await rules(enabled=True, visit_enabled=False)
    alice = await customer("alice")
    async with UnitOfWork() as s:
        code = (await iam.get_user_brief(s, alice.user_id)).code  # type: ignore[union-attr]
        out = await iam.login_wechat(s, "mock:newbie", None, code)
    await drain()
    newbie = await iam_principal(out.token)
    await play_and_pay(t.ids["T001"], newbie)
    assert await bal(alice) == 50
    await play_and_pay(t.ids["T002"], newbie)
    assert await bal(alice) == 50


async def iam_principal(token: str):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await iam.resolve_token(s, token)


async def test_expiry_fifo():
    """S18-AC-05：先扣最早过期的；到期部分写过期行；YEAR_END 到当年年底。"""
    await setup_pricing()
    await rules(enabled=True, expiry_mode="ROLLING", expiry_months=1)
    alice = await customer("alice")
    await adjust(alice, 10)
    advance(10 * 24 * 60)
    await adjust(alice, 20)
    await adjust(alice, -5)  # 扣第一批
    advance(25 * 24 * 60)  # 第一批到期，第二批还没到
    async with UnitOfWork() as s:
        assert await points.expire_due(s) == 1
    assert await bal(alice) == 20
    async with UnitOfWork() as s:
        n = await s.scalar(
            select(func.count()).where(
                PointsLedger.user_id == alice.user_id, PointsLedger.kind == "EXPIRE"
            )
        )
        lots = list(await s.scalars(select(PointsLot).where(PointsLot.user_id == alice.user_id)))
    assert n == 1 and sorted(x.remaining for x in lots) == [0, 20]
    s_ = PointsSettings(expiry_mode="YEAR_END")
    assert points.expires_at(s_, datetime(2026, 12, 31, 16, 30, tzinfo=UTC)) == datetime(
        2027, 12, 31, 16, 0, tzinfo=UTC
    )  # 上海已是 2027-01-01 → 2027 年底
    assert points.expires_at(s_, datetime(2026, 6, 1, tzinfo=UTC)) == datetime(
        2026, 12, 31, 16, 0, tzinfo=UTC
    )
    assert points.expires_at(PointsSettings(expiry_mode="NEVER"), clock.now()) is None


async def _product() -> Any:
    async with UnitOfWork() as s:
        cat = await catalog.create_category(
            s, CategoryIn(name="周边", pay_timing="IMMEDIATE"), actor=MANAGER
        )
        return await catalog.create_product(
            s,
            CatalogProductIn(category_id=cat.id, code="DICE", name="骰子", price_fen=1000),
            actor=MANAGER,
        )


async def _reward(**kw: Any):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await points.save_reward(s, RewardIn(**kw), actor=MANAGER)


async def _redeem(p, reward_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await points.redeem(s, p.user_id, reward_id, actor=p)


async def test_coupon_and_points_share_transaction() -> None:
    """S50-AC-05：发券后回滚，积分、兑换库存与券都要恢复，重试只发一张。"""
    await setup_pricing()
    await rules(enabled=True)
    alice = await customer("alice")
    assert alice.user_id is not None
    await adjust(alice, 500)
    tpl = await _template("AMOUNT_OFF", "抵扣 5 元", off_fen=500)
    reward = await _reward(
        name="5 元券", cost=500, kind="COUPON", coupon_template_id=tpl.id, stock=1
    )
    with pytest.raises(RuntimeError, match="模拟回滚"):
        async with UnitOfWork() as s:
            red = await points.redeem(s, alice.user_id, reward.id, actor=alice)
            assert red.coupon_id is not None
            assert len(await promotions.my_coupons(s, alice.user_id)) == 1
            raise RuntimeError("模拟回滚")
    assert await bal(alice) == 500
    async with UnitOfWork() as s:
        assert await promotions.my_coupons(s, alice.user_id) == []
    issued = await _redeem(alice, reward.id)
    assert await bal(alice) == 0
    async with UnitOfWork() as s:
        (coupon,) = await promotions.my_coupons(s, alice.user_id)
        assert coupon.id == issued.coupon_id


async def test_redeem_coupon_and_product():
    """S18-AC-06：发券；兑换单核销、取消、超时作废；积分、库存、限兑、欠款拒绝。"""
    t = await setup_pricing()
    await rules(enabled=True, redeem_hold_days=7)
    alice, bob = await customer("alice"), await customer("bob")
    await adjust(alice, 1000)
    tpl = await _template("AMOUNT_OFF", "抵扣 5 元", off_fen=500)
    coupon = await _reward(
        name="5 元券", cost=500, kind="COUPON", coupon_template_id=tpl.id, stock=1
    )
    r = await _redeem(alice, coupon.id)
    assert r.status == "ISSUED" and r.coupon_id is not None
    async with UnitOfWork() as s:
        issued = await s.get(Coupon, r.coupon_id)
    assert issued is not None and issued.reason == "积分兑换：5 元券"
    assert issued.source_code == "POINTS_REDEEM" and issued.source_params == {"name": "5 元券"}
    assert await bal(alice) == 500
    assert (await error(_redeem(alice, coupon.id))).code == "MBR_REWARD_OUT_OF_STOCK"
    assert await bal(alice) == 500

    prod = await _product()
    dice = await _reward(
        name="骰子", cost=100, kind="PRODUCT", product_id=prod.id, per_user_limit=2
    )
    assert dice.target_name == "骰子"
    a = await _redeem(alice, dice.id)
    b = await _redeem(alice, dice.id)
    assert a.status == "PENDING" and len(a.code or "") == 6
    assert (await error(_redeem(alice, dice.id))).code == "MBR_REWARD_LIMIT"
    async with UnitOfWork() as s:
        await points.cancel(s, alice.user_id, b.id, actor=alice)
    assert await bal(alice) == 400
    async with UnitOfWork() as s:
        found = await points.find_by_code(s, a.code or "")
        used = await points.use(s, found.id, actor=CLERK)
    assert used.status == "USED" and used.user_code
    c = await _redeem(alice, dice.id)
    advance(8 * 24 * 60)
    async with UnitOfWork() as s:
        await points.expire_due(s)
        assert (await s.get(PointsRedemption, c.id)).status == "EXPIRED"  # type: ignore[union-attr]
    assert await bal(alice) == 400

    big = await _reward(name="大奖", cost=100000, kind="COUPON", coupon_template_id=tpl.id)
    assert (await error(_redeem(alice, big.id))).code == "MBR_POINTS_INSUFFICIENT"
    await adjust(bob, 500)
    async with UnitOfWork() as s:
        await orders.create_debt_orders(
            s, items=[item(t.ids["T001"], 60, bob.user_id)], actor=MANAGER
        )
    assert (await error(_redeem(bob, dice.id))).code == "MBR_POINTS_DEBT"
    assert await bal(bob) == 500


async def _badges(**over: Any) -> None:
    defs = [
        BadgeDef(code="FIRST_VISIT", name="初来乍到", kind="VISITS", threshold=1, active=True),
        BadgeDef(code="CRITIC", name="点评家", kind="RATINGS", threshold=1, active=True),
    ]
    for d in defs:
        for k, v in over.get(d.code, {}).items():
            setattr(d, k, v)
    async with UnitOfWork() as s:
        await badges.put_settings(s, BadgeSettings(badges=defs), actor=MANAGER)


async def test_badges_kept():
    """S18-AC-07：达到门槛发一次并保留；提高门槛仍保留；下架后不展示但记录还在。"""
    t = await setup_pricing()
    await _badges()
    alice = await customer("alice")
    await register(t.ids["T001"], 1, [await identity_code(alice)])
    await drain()
    async with UnitOfWork() as s:
        got = {b.code: b for b in await badges.check(s, alice.user_id)}
    assert got["FIRST_VISIT"].awarded_at is not None and got["CRITIC"].awarded_at is None
    await _badges(FIRST_VISIT={"threshold": 5})
    async with UnitOfWork() as s:
        got = {b.code: b for b in await badges.check(s, alice.user_id)}
    assert got["FIRST_VISIT"].awarded_at is not None and got["FIRST_VISIT"].progress == 1
    await _badges(FIRST_VISIT={"active": False})
    async with UnitOfWork() as s:
        got = {b.code: b for b in await badges.check(s, alice.user_id)}
        n = await s.scalar(select(func.count()).where(UserBadge.user_id == alice.user_id))
    assert "FIRST_VISIT" not in got and n == 1


async def test_badge_tiers():
    """S18-AC-07：徽章分三级，达到哪级升到哪级、可以跳级；门槛改高不降级；门槛必须逐级变大。"""
    t = await setup_pricing()
    await _badges(CRITIC={"threshold": 1, "threshold_2": 2, "threshold_3": 4})
    w = await make_world()
    alice = await customer("alice")
    await register(t.ids["T001"], 1, [await identity_code(alice)])
    titles = []
    for name in ("卡坦", "璀璨宝石", "阿瓦隆", "花见小路"):
        title, _, copy = await make_copy(w, name)
        await place(copy.id, t.ids["T001"])
        titles.append(title)

    async def critic():
        async with UnitOfWork() as s:
            return {b.code: b for b in await badges.check(s, alice.user_id)}["CRITIC"]

    b = await critic()
    assert (b.tier, b.threshold, b.thresholds, b.awarded_at) == (0, 1, [1, 2, 4], None)
    async with UnitOfWork() as s:
        await ratings.rate(s, alice.user_id, titles[0].id, 4)
    b = await critic()
    assert (b.tier, b.threshold, b.progress) == (1, 2, 1) and b.awarded_at is not None
    first = b.awarded_at
    for title in titles[1:]:
        async with UnitOfWork() as s:
            await ratings.rate(s, alice.user_id, title.id, 4)
    b = await critic()  # 从一级直接跳到三级
    assert (b.tier, b.threshold, b.progress) == (3, 4, 4)
    assert b.awarded_at == first and b.tier_awarded_at is not None
    await _badges(CRITIC={"threshold": 5, "threshold_2": 6, "threshold_3": 7})
    b = await critic()
    assert b.tier == 3 and b.progress == 4
    await _badges(CRITIC={"threshold": 1, "threshold_2": None, "threshold_3": None})
    assert (await critic()).tier == 1  # 改成单级徽章时按单级展示
    with pytest.raises(ValidationError):
        BadgeDef(code="X1", name="x", kind="VISITS", threshold=5, threshold_2=5)
    with pytest.raises(ValidationError):
        BadgeDef(code="X1", name="x", kind="VISITS", threshold=1, threshold_3=5)


async def test_badge_art():
    """S18-AC-07：徽章可以选素材，顾客看到的徽章带素材名；预置徽章都配了素材；素材名格式不对时拒绝。"""
    await setup_pricing()
    assert all(d.icon for d in badges.DEFAULT_BADGES)
    await _badges(CRITIC={"icon": "comment"})
    alice = await customer("alice")
    async with UnitOfWork() as s:
        got = {b.code: b for b in await badges.check(s, alice.user_id)}
    assert got["CRITIC"].icon == "comment" and got["FIRST_VISIT"].icon is None
    with pytest.raises(ValidationError):
        BadgeDef(code="X1", name="x", kind="VISITS", threshold=1, icon="Bad Name!")


async def test_permissions():
    """S18-AC-08：店员不能改规则、调积分；顾客只能看自己的。"""
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    h = {"Idempotency-Key": "k1"}
    async with client(CLERK) as c:
        r = await c.put("/api/v1/mbr/points/settings", json={"enabled": True}, headers=h)
        assert r.status_code == 403
        r = await c.post(
            f"/api/v1/mbr/users/{alice.user_id}/points/adjust",
            json={"delta": 10, "reason": "x"},
            headers=h,
        )
        assert r.status_code == 403
    async with client(bob) as c:
        assert (await c.get(f"/api/v1/mbr/users/{alice.user_id}/points")).status_code == 403
        r = await c.get("/api/v1/mbr/me/points")
        assert r.status_code == 200 and r.json()["balance"] == 0
    async with client(MANAGER) as c:
        r = await c.post(
            f"/api/v1/mbr/users/{alice.user_id}/points/adjust",
            json={"delta": 10, "reason": "补发"},
            headers=h,
        )
        assert r.status_code == 200 and r.json()["balance"] == 10


async def test_user_deleted():
    """S18-AC-09：注销删除积分账本、兑换单、徽章。"""
    t = await setup_pricing()
    await rules(enabled=True)
    await _badges()
    alice = await customer("alice")
    order_sess = await register(t.ids["T001"], 1, [await identity_code(alice)])
    await drain()
    prod = await _product()
    dice = await _reward(name="骰子", cost=5, kind="PRODUCT", product_id=prod.id)
    await _redeem(alice, dice.id)
    async with UnitOfWork() as s:
        await badges.check(s, alice.user_id)
    advance(30)
    co = await _start([order_sess.seats[0].id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=alice) == []
    await drain()
    async with UnitOfWork() as s:
        for model in (PointsLedger, PointsLot, PointsRedemption, UserBadge):
            assert (
                await s.scalar(select(func.count()).where(model.user_id == alice.user_id)) == 0
            ), model
