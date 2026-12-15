"""S10a 优惠券：S10a-AC-05、07。T0 周六，每小时 1200。"""

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.iam import service as iam_service
from app.plt.models import AuditLog
from app.ses import service as ses
from app.ses.schemas import CheckoutIn
from app.txn.models import Coupon
from app.txn.schemas import CouponIssueIn, CouponTemplateIn, PromotionIn, PromotionUpdate
from app.txn.service import orders, pay, promotions
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, advance, customer, error, identity_code, register
from tests.ses.test_checkout import _cash, drain
from tests.txn.helpers import MANAGER, setup_pricing


async def _template(kind: str, name: str, stackable: bool = False, days: int = 30, **cfg: Any):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await promotions.create_template(
            s,
            CouponTemplateIn(
                kind=kind, name=name, config=cfg, valid_days=days, stackable=stackable
            ),  # type: ignore[arg-type]
            actor=MANAGER,
        )


async def _issue(template_id, user, count: int = 1):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        brief = await iam_service.get_user_brief(s, user.user_id)
        assert brief is not None
        return await promotions.issue(
            s,
            CouponIssueIn(
                template_id=template_id, user_code=brief.code, count=count, reason="测试"
            ),
            actor=MANAGER,
        )


async def _checkout(seat_ids, payer=None):  # type: ignore[no-untyped-def]
    text = await identity_code(payer) if payer else None
    async with UnitOfWork() as s:
        return await ses.start_checkout(
            s, CheckoutIn(seat_ids=list(seat_ids), payer_text=text), actor=CLERK
        )


async def _view(order, user):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await pay.pay_view(s, order.pay_code, user=user)


async def _apply(order, user, coupon_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await pay.apply_coupon(s, order.pay_code, coupon_id, user=user)


async def _coupon(cid):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await s.get(Coupon, cid)


async def test_auto_select_change_release_and_use():
    t = await setup_pricing()
    u = await customer("付款人")
    friend = await customer("朋友")
    small = await _template("AMOUNT_OFF", "满20减3", threshold_fen=2000, off_fen=300)
    big = await _template("PERCENT_OFF", "八折", pay_pct=80, max_off_fen=1000)
    hours = await _template("HOURS", "抵1小时", hours=1)
    [c_small] = await _issue(small.id, u)
    [c_big] = await _issue(big.id, u)
    [c_hours] = await _issue(hours.id, u)
    [c_friend] = await _issue(small.id, friend)
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog).where(AuditLog.action == "txn.coupon.issue"))

    # 付款人替两个玩家（一个是朋友的）结账：2 小时 × 2 = 4800
    s1 = await register(t.ids["T001"], 2, [await identity_code(friend)])
    advance(120)
    co = await _checkout([x.id for x in s1.seats], payer=u)
    # 自动选最大的：抵 1 小时 1200 > 八折 960 > 满减 300
    assert [(x.kind, x.amount_fen) for x in co.order.lines][-1] == ("COUPON", -1200)
    assert co.order.total_fen == 3600
    assert (await _coupon(c_hours.id)).status == "LOCKED"

    view = await _view(co.order, u)
    assert view.coupon_changeable
    opts = {o.id: (o.off_fen, o.current) for o in view.coupons}
    assert opts == {c_hours.id: (1200, True), c_big.id: (960, False), c_small.id: (300, False)}
    # 朋友打开这张订单看到的是自己的券
    assert {o.id for o in (await _view(co.order, friend)).coupons} == {c_friend.id}

    # 换成满减，再不用券
    view = await _apply(co.order, u, c_small.id)
    assert view.total_fen == 4500 and (await _coupon(c_hours.id)).status == "AVAILABLE"
    assert [x.amount_fen for x in view.lines if "优惠券" in x.description] == [-300]
    async with UnitOfWork() as s:
        cl = (await orders.get_order(s, co.order.id)).lines[-1]
    assert (cl.description, cl.desc_code, cl.desc_params) == (
        "优惠券（满20减3）",
        "COUPON",
        {"name": "满20减3"},
    )
    view = await _apply(co.order, u, None)
    async with UnitOfWork() as s:
        rv = (await orders.get_order(s, co.order.id)).lines[-1]
    assert rv.description == "取消优惠券（满20减3）" and rv.desc_code == "LINE_REVERSAL"
    assert rv.desc_params == {
        "inner_code": "COUPON",
        "inner_params": {"name": "满20减3"},
        "inner_description": "优惠券（满20减3）",
    }
    assert view.total_fen == 4800 and (await _coupon(c_small.id)).status == "AVAILABLE"
    # 别人的券不能用
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co.order.pay_code, c_friend.id, user=u))
    assert e.code == "TXN_COUPON_NOT_FOUND"
    view = await _apply(co.order, u, c_big.id)
    assert view.total_fen == 3840

    # 另一张订单抢同一张券：失败
    s2 = await register(t.ids["T002"], 1)
    advance(60)
    co2 = await _checkout([s2.seats[0].id])
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co2.order.pay_code, c_big.id, user=u))
    assert e.code == "TXN_COUPON_USED"

    # 取消结账：券回到可用；重新发起时再自动选
    async with UnitOfWork() as s:
        await ses.cancel_checkout(s, co.id, actor=CLERK)
    assert (await _coupon(c_big.id)).status == "AVAILABLE"
    co3 = await _checkout([x.id for x in s1.seats], payer=u)
    assert (await _coupon(c_hours.id)).order_id == co3.order.id

    # 有付款后不能换券；付清后已使用
    await _cash(co3.order.id, 100)
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co3.order.pay_code, None, user=u))
    assert e.code == "TXN_COUPON_LOCKED_ORDER"
    assert not (await _view(co3.order, u)).coupon_changeable
    await _cash(co3.order.id, co3.order.total_fen - 100)
    await drain()
    c = await _coupon(c_hours.id)
    assert c.status == "USED" and c.used_at is not None


async def test_stackable_expired_and_zero_total():
    t = await setup_pricing()
    u = await customer("付款人")
    async with UnitOfWork() as s:
        await promotions.create_promotion(
            s,
            PromotionIn(kind="TIME_DISCOUNT", name="九折", config={"pay_pct": 90}),
            actor=MANAGER,
        )
    plain = await _template("AMOUNT_OFF", "无门槛减5", off_fen=500)
    stack = await _template("AMOUNT_OFF", "可叠加减5", stackable=True, off_fen=500)
    [c_plain] = await _issue(plain.id, u)
    s1 = await register(t.ids["T001"], 1)
    advance(60)
    co = await _checkout([s1.seats[0].id], payer=u)
    # 玩家用了不可叠加的限时折扣：不可叠加的券用不上
    assert [x.kind for x in co.order.lines] == ["SEAT_TIME", "PROMOTION"]
    assert {o.id: o.off_fen for o in (await _view(co.order, u)).coupons} == {c_plain.id: 0}
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co.order.pay_code, c_plain.id, user=u))
    assert e.code == "TXN_COUPON_NOT_APPLICABLE"
    # 可叠加的券也不行：限时折扣本身不可叠加
    [c_stack] = await _issue(stack.id, u)
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co.order.pay_code, c_stack.id, user=u))
    assert e.code == "TXN_COUPON_NOT_APPLICABLE"

    # 没有优惠的玩家：减到 0 直接付清
    big = await _template("AMOUNT_OFF", "减100", off_fen=10000)
    [c_big] = await _issue(big.id, u)
    async with UnitOfWork() as s:
        for p in await promotions.list_promotions(s):
            await promotions.update_promotion(
                s,
                p.id,
                PromotionUpdate(
                    kind=p.kind, name=p.name, active=False, config=p.config, version=p.version
                ),  # type: ignore[arg-type]
                actor=MANAGER,
            )
    s2 = await register(t.ids["T002"], 1)
    advance(60)
    co2 = await _checkout([s2.seats[0].id])
    view = await _apply(co2.order, u, c_big.id)
    assert view.total_fen == 0 and view.status == "PAID"
    assert (await _coupon(c_big.id)).status == "USED"

    # 过期的券不能选
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=31)))
    s3 = await register(t.ids["T001"], 1)
    advance(60)
    co3 = await _checkout([x.id for x in s3.seats if x.status == "ACTIVE"], payer=u)
    assert [x.kind for x in co3.order.lines] == ["SEAT_TIME"]
    async with UnitOfWork() as s:
        e = await error(pay.apply_coupon(s, co3.order.pay_code, c_plain.id, user=u))
    assert e.code == "TXN_COUPON_EXPIRED"


async def test_admin_and_customer_api():
    """AC-07：无权限 403；顾客只看到自己的券；作废写审计。"""
    await setup_pricing()
    u = await customer("顾客")
    other = await customer("别人")
    tpl = await _template("AMOUNT_OFF", "减5", off_fen=500)
    [c] = await _issue(tpl.id, u)
    await _issue(tpl.id, other)
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    async with client(staff) as cl:
        assert (await cl.get("/api/v1/txn/admin/coupons")).status_code == 403
    async with client(u) as cl:
        mine = (await cl.get("/api/v1/txn/me/coupons")).json()
        assert [x["id"] for x in mine] == [str(c.id)] and mine[0]["expired"] is False
        assert (await cl.get("/api/v1/txn/admin/coupon-templates")).status_code == 403
    async with client(mgr) as cl:
        r = await cl.post(
            f"/api/v1/txn/admin/coupons/{c.id}/revoke",
            json={"reason": "发错了"},
            headers={"Idempotency-Key": "r1"},
        )
        assert r.status_code == 200 and r.json()["status"] == "REVOKED"
        r = await cl.post(
            f"/api/v1/txn/admin/coupons/{c.id}/revoke",
            json={"reason": "再来"},
            headers={"Idempotency-Key": "r2"},
        )
        assert r.status_code == 409
        assert len((await cl.get("/api/v1/txn/admin/coupons")).json()) == 2
        r = await cl.post(
            "/api/v1/txn/admin/coupon-templates",
            json={"kind": "HOURS", "name": "x", "config": {}, "valid_days": 7},
            headers={"Idempotency-Key": "t1"},
        )
        assert r.status_code == 400
    async with client(u) as cl:
        assert (await cl.get("/api/v1/txn/me/coupons")).json() == []
    async with UnitOfWork() as s:
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "txn.coupon.revoke"))
        assert audit is not None and audit.reason == "发错了"
