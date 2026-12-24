"""S5c 团购券与退款（S5c-AC-08~15）。"""

import asyncio
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.mbr.models import Membership, WalletLedger
from app.mbr.service import wallet
from app.plt.models import AuditLog
from app.txn.schemas import RefundIn, VoucherRedeemIn, VoucherTypeIn
from app.txn.service import catalog, orders, pay, refunds, sales, vouchers
from tests.mbr.helpers import buy, cfg, make_product, pay_offline, quote, reds, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import customer, error
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback


async def voucher_type(**kw) -> uuid.UUID:  # type: ignore[no-untyped-def]
    data = {"platform": "MEITUAN", "name": "券", "settle_price_fen": 3000, **kw}
    async with UnitOfWork() as s:
        return (await catalog.create_voucher_type(s, VoucherTypeIn(**data), actor=MANAGER)).id


async def redeem(order_id: uuid.UUID, type_id: uuid.UUID, code: str, seat=None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await vouchers.redeem(
            s,
            order_id,
            VoucherRedeemIn(voucher_type_id=type_id, code=code, seat_id=seat),
            actor=CASHIER,
        )


async def do_refund(order_id: uuid.UUID, payment_id: uuid.UUID, amount: int):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        rid = await refunds.refund(
            s,
            order_id,
            RefundIn(payment_id=payment_id, amount_fen=amount, reason="顾客要求"),
            actor=MANAGER,
        )
    return await refunds.outcome(rid)


async def _balance(user) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        w = await wallet.balance(s, user.user_id)
    return w.principal_fen, w.bonus_fen


async def test_fixed_voucher_once():
    """S5c-AC-08：面值 50 元的券抵扣 5000；同券码再核销 409；会员卡订单不能用券。"""
    t = await setup_pricing()
    vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=5000)
    a = await quote(item(t.ids["T001"], 300), item(t.ids["T001"], 300))  # 6000 + 6000（封顶）
    out = await redeem(a.id, vt, " ab12-34cd ")
    assert out.paid_fen == 5000 and out.payments[0].channel == "VOUCHER"
    assert out.vouchers[0].code == "AB12-34CD" and out.vouchers[0].settle_price_fen == 3000
    b = await quote(item(t.ids["T001"], 100))
    assert (await error(redeem(b.id, vt, "AB12-34CD"))).code == "TXN_VOUCHER_USED"
    alice = await customer("alice")
    p = await make_product("M", cfg(holiday="FREE"))
    async with UnitOfWork() as s:
        mo = await sales.create_membership_order(s, p.id, user_id=None, actor=alice)
    assert (await error(redeem(mo.id, vt, "ZZZZ1"))).code == "TXN_VOUCHER_NOT_ALLOWED"
    # 并发核销同一券码：只有一个成功
    c1, c2 = await quote(item(t.ids["T001"], 100)), await quote(item(t.ids["T001"], 100))
    res = await asyncio.gather(
        redeem(c1.id, vt, "SAME01"), redeem(c2.id, vt, "SAME01"), return_exceptions=True
    )
    assert sum(1 for r in res if not isinstance(r, Exception)) == 1


async def test_hours_voucher():
    """S5c-AC-09：抵扣 2 小时，玩家计费 180 分钟、时长费 3600 → 抵扣 2400。"""
    t = await setup_pricing()
    vt = await voucher_type(kind="HOURS", hours=2)
    it = item(t.ids["T001"], 180)
    o = await quote(it)
    assert o.total_fen == 3600
    assert (await error(redeem(o.id, vt, "H0001"))).code == "TXN_VOUCHER_SEAT_REQUIRED"
    out = await redeem(o.id, vt, "H0001", seat=it.seat_id)
    assert out.paid_fen == 2400 and out.due_fen == 1200


async def test_wechat_partial_then_rest():
    """S5c-AC-10：微信付清后部分退 3000，再退剩余；refunded_fen = 已付；再退 400。"""
    t = await setup_pricing()
    alice = await customer("alice")
    o = await quote(item(t.ids["T001"], 300))  # 6000
    async with UnitOfWork() as s:
        init = await pay.initiate(s, o.pay_code, user=alice)
    assert await _callback(init.payment_id, 6000)
    async with UnitOfWork() as s:
        opts = await refunds.refund_options(s, o.id)
    assert [(x.channel, x.refundable_fen, x.suggested_fen) for x in opts.options] == [
        ("WECHAT", 6000, 6000)
    ]
    r1 = await do_refund(o.id, init.payment_id, 3000)
    assert r1.refunded_fen == 3000 and r1.refunds[0].status == "SUCCEEDED"
    assert r1.status == "PAID"
    r2 = await do_refund(o.id, init.payment_id, 3000)
    assert r2.refunded_fen == 6000 == r2.paid_fen
    assert (await error(do_refund(o.id, init.payment_id, 1))).code == "TXN_REFUND_TOO_MUCH"
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "txn.refund"))


async def test_wallet_refund_restores_buckets():
    """S5c-AC-11：储值按比例付清的订单全额退款，本金 / 赠送按原比例退回。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 10000}])
    await topup(alice, 30000)
    o = await quote(item(t.ids["T001"], 100))  # 2000
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)
        paid = await orders.get_order(s, o.id)
    assert await _balance(alice) == (28500, 9500)
    out = await do_refund(o.id, paid.payments[0].id, 2000)
    assert out.refunded_fen == 2000
    assert await _balance(alice) == (30000, 10000)
    async with UnitOfWork() as s:
        types = (await s.execute(select(WalletLedger.type))).scalars().all()
    assert types.count("REFUND") == 2


async def test_membership_refund_by_remaining_days():
    """S5c-AC-12：30 天卡用了 10 天，参考 = 已付 × 20/30；退款后卡 REFUNDED，结账不再优惠。"""
    t = await setup_pricing()
    alice = await customer("alice")
    p = await make_product("M30", cfg(holiday="FREE"), price=9000)
    o = await buy(alice, p.id)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=10)))
    async with UnitOfWork() as s:
        opts = await refunds.refund_options(s, o.id)
    assert opts.options[0].suggested_fen == 9000 * 20 // 30
    out = await do_refund(o.id, opts.options[0].payment_id, 6000)
    assert out.refunded_fen == 6000
    async with UnitOfWork() as s:
        assert (await s.execute(select(Membership.status))).scalar_one() == "REFUNDED"
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=4)))  # T0 + 14 天，周六
    assert reds(await quote(item(t.ids["T001"], 100, alice.user_id))) == []


async def test_topup_refund_voids_bonus():
    """S5c-AC-13：充 300 送 30，已按比例花 110；参考 = 当前本金；退款后本金 0、赠送按比例作废。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    top = await topup(alice, 30000)
    o = await quote(item(t.ids["T001"], 300), item(t.ids["T001"], 250))  # 6000 + 5000
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)
    assert await _balance(alice) == (20000, 2000)
    async with UnitOfWork() as s:
        opts = await refunds.refund_options(s, top.id)
    assert opts.options[0].suggested_fen == 20000
    out = await do_refund(top.id, opts.options[0].payment_id, 20000)
    assert out.refunded_fen == 20000
    assert await _balance(alice) == (0, 0)  # 赠送作废 3000 × 2/3 = 2000
    assert (
        await error(do_refund(top.id, opts.options[0].payment_id, 100))
    ).code == "MBR_WALLET_INSUFFICIENT"


async def test_voucher_refund_reverses_and_code_reusable():
    """S5c-AC-14：撤销团购券（只能整张），同券码可以再次核销。"""
    t = await setup_pricing()
    vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=2000)
    o = await quote(item(t.ids["T001"], 100))  # 2000
    out = await redeem(o.id, vt, "RE0001")
    assert out.status == "PAID"
    pid = out.payments[0].id
    assert (await error(do_refund(o.id, pid, 1000))).code == "TXN_REFUND_VOUCHER_FULL_ONLY"
    back = await do_refund(o.id, pid, 2000)
    assert back.vouchers[0].status == "REVERSED"
    o2 = await quote(item(t.ids["T001"], 100))
    assert (await redeem(o2.id, vt, "RE0001")).status == "PAID"


async def test_concurrent_refunds_and_permissions():
    """S5c-AC-15：两个全额退款并发，一个成功；没有 txn.refund 的店员 403；未付清的订单 409。"""
    t = await setup_pricing()
    o = await quote(item(t.ids["T001"], 100))
    paid = await pay_offline(o.id, 2000)
    pid = paid.payments[0].id
    res = await asyncio.gather(
        do_refund(o.id, pid, 2000), do_refund(o.id, pid, 2000), return_exceptions=True
    )
    assert sorted(type(r).__name__ for r in res) == ["AppError", "OrderOut"]
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, o.id)).refunded_fen == 2000
    q = await quote(item(t.ids["T001"], 100))
    async with client(CASHIER) as c:
        r = await c.get(f"/api/v1/txn/orders/{q.id}/refund-options")
        assert r.status_code == 403
    async with client(MANAGER) as c:
        r = await c.post(
            f"/api/v1/txn/orders/{q.id}/refunds",
            json={"payment_id": str(pid), "amount_fen": 1, "reason": "x"},
            headers={"Idempotency-Key": "r"},
        )
        assert r.status_code == 409 and r.json()["code"] == "TXN_ORDER_NOT_REFUNDABLE"
