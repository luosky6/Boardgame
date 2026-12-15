"""S5b 储值：充值入账、储值支付折扣、扣款顺序、部分支付、并发、调整（S5b-AC-09~12、14、15）。"""

import asyncio
import uuid
from dataclasses import astuple

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.mbr.models import WalletLedger
from app.mbr.service import wallet
from app.mbr.service.wallet import plan_payment, split_debit
from app.plt.models import AuditLog
from app.txn.service import orders, pay, sales
from tests.mbr.helpers import buy, cfg, make_product, pay_offline, quote, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import customer, error, identity_code
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback


async def _balance(user) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        w = await wallet.balance(s, user.user_id)
    return w.principal_fen, w.bonus_fen


async def _ledger() -> list[tuple[str, str, int]]:
    async with UnitOfWork() as s:
        rows = await s.execute(select(WalletLedger).order_by(WalletLedger.created_at))
        return [(e.type, e.bucket, e.amount_fen) for e in rows.scalars()]


async def _wallet_pay(order_id: uuid.UUID, user):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, order_id, payer_user_id=user.user_id, actor=user)
        return await orders.get_order(s, order_id)


def test_plan_and_split_pure():
    assert astuple(plan_payment(40000, 10000, 0, 90)) == (10000, 1000, 0, 9000)
    assert astuple(plan_payment(5000, 10000, 0, 90)) == (5555, 555, 0, 5000)
    assert astuple(plan_payment(5000, 2000, 5000, 90)) == (2000, 200, 3200, 5000)
    assert astuple(plan_payment(100, 0, 300, 100)) == (0, 0, 100, 100)
    assert split_debit(9000, 30000, 10000, "PROPORTIONAL") == (6750, 2250)
    assert split_debit(100, 1, 1000, "PROPORTIONAL") == (0, 100)
    assert split_debit(1000, 1000, 1, "PROPORTIONAL") == (999, 1)
    assert split_debit(1000, 300, 900, "PROPORTIONAL") == (250, 750)
    assert split_debit(500, 300, 900, "PRINCIPAL_FIRST") == (300, 200)
    assert split_debit(500, 300, 900, "BONUS_FIRST") == (0, 500)
    assert split_debit(1000, 300, 900, "BONUS_FIRST") == (100, 900)


async def test_topup_credits_once():
    """S5b-AC-09：充 300 送 50；回调重放只入账一次；非档位金额 400。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 5000}])
    async with UnitOfWork() as s:
        assert (
            await error(sales.create_topup_order(s, 12300, user_id=None, actor=alice))
        ).code == ("MBR_TOPUP_AMOUNT_INVALID")
        order = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
        view = await pay.pay_view(s, order.pay_code, user=alice)
    assert not view.wallet_allowed and "赠送 ¥50" in order.lines[0].description
    line = order.lines[0]
    assert (line.desc_code, line.desc_params) == (
        "TOPUP",
        {"principal_fen": 30000, "bonus_fen": 5000},
    )
    async with UnitOfWork() as s:
        init = await pay.initiate(s, order.pay_code, user=alice)
    for _ in range(3):
        assert await _callback(init.payment_id, 30000)
    assert await _balance(alice) == (30000, 5000)
    assert await _ledger() == [("TOPUP", "PRINCIPAL", 30000), ("BONUS", "BONUS", 5000)]
    # 充值订单不能用储值支付
    async with UnitOfWork() as s:
        order2 = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    assert (await error(_wallet_pay(order2.id, alice))).code == "TXN_WALLET_NOT_ALLOWED"


async def test_wallet_discount_proportional():
    """S5b-AC-10：本金 300、赠送 100，9 折，付 100 元：折扣 10，扣 90，按比例 67.5 / 22.5。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 10000}], pay_discount_pct=90)
    await topup(alice, 30000)
    out = await quote(item(t.ids["T001"], 250), item(t.ids["T001"], 250))  # 5000 × 2
    assert (out.total_fen, out.wallet_discountable_fen, out.wallet_price_fen) == (
        10000,
        10000,
        9000,
    )
    done = await _wallet_pay(out.id, alice)
    assert (done.status, done.total_fen, done.paid_fen) == ("PAID", 9000, 9000)
    assert done.lines[-1].kind == "WALLET_DISCOUNT" and done.lines[-1].amount_fen == -1000
    assert done.lines[-1].description == "储值支付折扣（90%）"
    assert (done.lines[-1].desc_code, done.lines[-1].desc_params) == (
        "WALLET_PAY_DISCOUNT",
        {"pct": 90},
    )
    assert done.payments[0].channel == "WALLET"
    assert await _balance(alice) == (30000 - 6750, 10000 - 2250)
    assert (await _ledger())[-2:] == [("SPEND", "PRINCIPAL", -6750), ("SPEND", "BONUS", -2250)]


async def test_partial_wallet_then_cash():
    """S5b-AC-11：余额 50 元，9 折付 100 元：覆盖原价 55.55，扣 50，剩 44.45 线下收齐。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 5000}], pay_discount_pct=90)
    await topup(alice, 5000)
    out = await quote(item(t.ids["T001"], 250), item(t.ids["T001"], 250))
    after = await _wallet_pay(out.id, alice)
    assert (after.status, after.paid_fen, after.due_fen) == ("QUOTED", 5000, 4445)
    assert after.wallet_discountable_fen == 4445 and after.wallet_price_fen == 4001
    assert await _balance(alice) == (0, 0)
    assert (await error(_wallet_pay(out.id, alice))).code == "MBR_WALLET_INSUFFICIENT"
    assert (await pay_offline(out.id, 4445)).status == "PAID"


async def test_concurrent_wallet_payments_never_negative():
    """S5b-AC-12（AC-07）：余额 50，两张 40 元订单并发储值支付：总扣款 = 50，不为负。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 5000}])
    await topup(alice, 5000)
    a = await quote(item(t.ids["T001"], 200))
    b = await quote(item(t.ids["T001"], 200))
    results = await asyncio.gather(
        _wallet_pay(a.id, alice), _wallet_pay(b.id, alice), return_exceptions=True
    )
    paid = sorted(r.paid_fen for r in results if not isinstance(r, Exception))
    assert paid == [1000, 4000]
    assert await _balance(alice) == (0, 0)
    assert sum(x[2] for x in await _ledger() if x[0] == "SPEND") == -5000


async def test_wallet_adjust_audited():
    """S5b-AC-14：调整追加 REVERSAL、留审计；扣成负数 400。"""
    await setup_pricing()
    alice = await customer("alice")
    async with UnitOfWork() as s:
        out = await wallet.adjust(
            s, alice.user_id, bucket="BONUS", amount_fen=500, reason="活动补发", actor=MANAGER
        )
    assert out.bonus_fen == 500
    async with UnitOfWork() as s:
        e = await error(
            wallet.adjust(
                s, alice.user_id, bucket="PRINCIPAL", amount_fen=-1, reason="x", actor=MANAGER
            )
        )
    assert e.code == "MBR_WALLET_NEGATIVE"
    assert await _ledger() == [("REVERSAL", "BONUS", 500)]
    async with UnitOfWork() as s:
        actions = (await s.execute(select(AuditLog.action, AuditLog.reason))).all()
    assert ("mbr.wallet.adjust", "活动补发") in actions
    async with client(CASHIER) as c:
        r = await c.post(
            f"/api/v1/mbr/admin/users/{alice.user_id}/wallet-adjust",
            json={"bucket": "BONUS", "amount_fen": 1, "reason": "x"},
            headers={"Idempotency-Key": "a1"},
        )
        assert r.status_code == 403


async def test_non_stackable_card_excluded_from_wallet_discount():
    """S5b-AC-15：用了不可叠加会员卡的玩家不享受储值支付折扣。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000}], pay_discount_pct=90)
    await topup(alice, 30000)
    await buy(alice, (await make_product("D", cfg(holiday=("DISCOUNT", 50)))).id)
    out = await quote(item(t.ids["T001"], 250, alice.user_id), item(t.ids["T001"], 250))
    assert out.total_fen == 2500 + 5000
    assert (out.wallet_discountable_fen, out.wallet_price_fen) == (5000, 2500 + 4500)
    stack = await make_product("S", cfg(holiday=("DISCOUNT", 50), stackable=True))
    bob = await customer("bob")
    await buy(bob, stack.id)
    out2 = await quote(item(t.ids["T001"], 250, bob.user_id))
    assert (out2.wallet_discountable_fen, out2.wallet_price_fen) == (2500, 2250)


async def test_http_wallet_pay_customer_and_staff():
    """C-07 储值支付（替别人付）；S-07 扫码扣储值；会员码过期 409。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 10000}])
    await topup(alice, 10000)
    a = await quote(item(t.ids["T001"], 100))
    async with client(alice) as c:
        r = await c.get(f"/api/v1/txn/pay/{a.pay_code}")
        assert r.json()["my_wallet_fen"] == 10000 and r.json()["wallet_price_fen"] == 2000
        r = await c.post(f"/api/v1/txn/pay/{a.pay_code}/wallet", headers={"Idempotency-Key": "w"})
        assert r.status_code == 200 and r.json()["status"] == "PAID"
        r = await c.post(f"/api/v1/txn/pay/{a.pay_code}/wallet", headers={"Idempotency-Key": "w"})
        assert r.status_code == 200  # 重放返回第一次的结果
    assert await _balance(alice) == (8000, 0)
    b = await quote(item(t.ids["T001"], 100))
    code = await identity_code(alice)
    async with client(CASHIER) as c:
        r = await c.post(
            f"/api/v1/txn/orders/{b.id}/wallet-payments",
            json={"text": code},
            headers={"Idempotency-Key": "s"},
        )
        assert r.status_code == 200 and r.json()["status"] == "PAID", r.text
        r = await c.post(
            f"/api/v1/txn/orders/{b.id}/wallet-payments",
            json={"text": "BGID:nope"},
            headers={"Idempotency-Key": "s2"},
        )
        assert r.status_code in (400, 409)
    assert await _balance(alice) == (6000, 0)
