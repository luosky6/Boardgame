"""S5a 线上支付：订单码视图隐私（AC-13）、发起支付、回调验签 / 重放 / 并发（AC-06）、超时关闭。"""

import asyncio
import uuid
from datetime import timedelta

from app.core import clock
from app.core.db import UnitOfWork
from app.txn.adapters.pay import mock_provider
from app.txn.models import Payment
from app.txn.schemas import OfflinePaymentIn
from app.txn.service import orders, pay
from tests.plt.helpers import client, count
from tests.ses.helpers import customer, error
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing


async def _order(table_id: uuid.UUID, minutes: int = 100, debtor: uuid.UUID | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        if debtor:
            return (
                await orders.create_debt_orders(
                    s, items=[item(table_id, minutes, debtor)], actor=MANAGER
                )
            )[0]
        return await orders.quote(
            s, checkout_id=uuid.uuid4(), items=[item(table_id, minutes)], actor=CASHIER
        )


async def _callback(payment_id: uuid.UUID, amount: int) -> bool:
    headers, body = mock_provider().build_notification(str(payment_id), amount)
    async with UnitOfWork() as s:
        return await pay.handle_callback(s, headers, body)


async def test_pay_view_privacy():
    """S5a-AC-13：任何登录用户可看报价单（只有编号、分钟、金额）；欠款单只有本人可见。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    quote = await _order(t.ids["T001"])
    async with UnitOfWork() as s:
        v = await pay.pay_view(s, quote.pay_code, user=bob)
    assert (v.code, v.due_fen, v.lines[0].minutes) == (quote.code, 2000, 100)
    assert "user" not in v.model_dump_json()
    debt = await _order(t.ids["T001"], debtor=alice.user_id)
    async with UnitOfWork() as s:
        assert (await error(pay.pay_view(s, debt.pay_code, user=bob))).code == "TXN_ORDER_NOT_FOUND"
        assert (await pay.pay_view(s, debt.pay_code, user=alice)).kind == "SEAT_DEBT"


async def test_initiate_callback_replay_and_bad_signature():
    t = await setup_pricing()
    alice = await customer("alice")
    order = await _order(t.ids["T001"])
    async with UnitOfWork() as s:
        p1 = await pay.initiate(s, order.pay_code, user=alice)
    async with UnitOfWork() as s:
        assert (await pay.initiate(s, order.pay_code, user=alice)).payment_id == p1.payment_id
    async with UnitOfWork() as s:
        e = await error(
            orders.record_offline_payment(
                s, order.id, OfflinePaymentIn(channel="CASH", amount_fen=100), actor=CASHIER
            )
        )
    assert e.code == "TXN_PAYMENT_IN_PROGRESS"
    headers, body = mock_provider().build_notification(str(p1.payment_id), p1.amount_fen)
    async with UnitOfWork() as s:
        e = await error(pay.handle_callback(s, {"x-mock-signature": "bad"}, body))
    assert e.status_code == 401
    assert not await _callback(p1.payment_id, p1.amount_fen - 1)  # 金额不符不入账
    assert await _callback(p1.payment_id, p1.amount_fen)
    assert await _callback(p1.payment_id, p1.amount_fen)  # 重放
    async with UnitOfWork() as s:
        o = await orders.get_order(s, order.id)
    assert (o.status, o.paid_fen, len(o.payments)) == ("PAID", 2000, 1)


async def test_concurrent_callbacks_book_once():
    """S5a-AC-06：同一回调并发到达，只入账一次。"""
    t = await setup_pricing()
    alice = await customer("alice")
    order = await _order(t.ids["T001"])
    async with UnitOfWork() as s:
        p = await pay.initiate(s, order.pay_code, user=alice)
    results = await asyncio.gather(*[_callback(p.payment_id, p.amount_fen) for _ in range(5)])
    assert all(results)
    async with UnitOfWork() as s:
        o = await orders.get_order(s, order.id)
    assert (o.status, o.paid_fen) == ("PAID", 2000)
    assert await count(Payment) == 1


async def test_timeout_closes_then_late_success_still_books():
    t = await setup_pricing()
    alice = await customer("alice")
    order = await _order(t.ids["T001"])
    async with UnitOfWork() as s:
        p = await pay.initiate(s, order.pay_code, user=alice)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=6)))
    async with UnitOfWork() as s:
        st = await pay.payment_status(s, p.payment_id, user=alice)
    assert (st.status, st.order_status) == ("CLOSED", "QUOTED")
    assert await _callback(p.payment_id, p.amount_fen)  # 关闭后才到的成功回调照常入账
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, order.id)).status == "PAID"


async def test_http_mock_pay_flow():
    t = await setup_pricing()
    alice = await customer("alice")
    order = await _order(t.ids["T001"])
    async with client(alice) as c:
        r = await c.get(f"/api/v1/txn/pay/{order.pay_code}")
        assert r.status_code == 200 and r.json()["due_fen"] == 2000
        r = await c.post(
            f"/api/v1/txn/pay/{order.pay_code}/wechat", headers={"Idempotency-Key": "k1"}
        )
        pid = r.json()["payment_id"]
        r = await c.post("/api/v1/txn/callbacks/wechat", content=b"{}")
        assert r.status_code == 401
        r = await c.post(f"/api/v1/_dev/txn/mock-pay/{pid}")
        assert r.json() == {"ok": True}
        r = await c.get(f"/api/v1/txn/payments/{pid}")
        assert r.json()["order_status"] == "PAID"
