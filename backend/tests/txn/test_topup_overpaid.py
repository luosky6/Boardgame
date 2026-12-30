"""S50-AC-01：迟到的线上付款造成充值多收，未入账的每笔原路全退。"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.plt.models import AuditLog
from app.txn.service import orders, pay, refunds, sales
from tests.iam.test_deletion import blocked
from tests.mbr.helpers import pay_offline, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import customer, error
from tests.txn.helpers import MANAGER, setup_pricing
from tests.txn.test_finance import reconcile, report, today
from tests.txn.test_pay import _callback
from tests.txn.test_refund_sweep import FakeProvider, _events, _order
from tests.txn.test_refunds import _balance, do_refund


def later(delta: timedelta) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + delta))


async def late_payment(
    *, cash: int = 10000, existing: bool = False
) -> tuple[Principal, uuid.UUID, uuid.UUID, uuid.UUID]:
    await setup_pricing()
    user = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    if existing:
        await topup(user, 30000)
    async with UnitOfWork() as s:
        order = await sales.create_topup_order(s, 30000, user_id=None, actor=user)
    async with UnitOfWork() as s:
        payment = await pay.initiate(s, order.pay_code, user=user)
    later(timedelta(minutes=6))
    async with UnitOfWork() as s:
        await pay.settle_overdue(s, payment.payment_id)
    paid = await pay_offline(order.id, cash)
    cash_id = next(p.id for p in paid.payments if p.channel == "CASH")
    later(timedelta(days=1))
    for _ in range(2):
        assert await _callback(payment.payment_id, 30000)
    after = await _order(order.id)
    assert after.overpaid and after.paid_fen == cash + 30000
    return user, order.id, cash_id, payment.payment_id


async def test_original_channels_only_and_deletion():
    user, oid, cash, online = await late_payment()
    assert await blocked(user) == ["TXN_REFUND_PENDING"]
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, oid)).overpayment_pending_fen == 40000
        assert (await pay.payment_status(s, online, user=user)).overpaid
        opts = (await refunds.refund_options(s, oid)).options
    assert {p.payment_id: (p.full_only, p.suggested_fen) for p in opts} == {
        cash: (True, 10000),
        online: (True, 30000),
    }
    assert (await error(do_refund(oid, online, 10000))).code == "TXN_TOPUP_FULL_ONLY"
    day = await today()
    later(timedelta(days=1))
    async with client(MANAGER) as c:
        for _ in range(2):
            r = await c.post(
                f"/api/v1/txn/orders/{oid}/refunds",
                json={"payment_id": str(cash), "amount_fen": 10000, "reason": "多收退现金"},
                headers={"Idempotency-Key": "return-cash"},
            )
            assert r.is_success, r.text
    assert await blocked(user) == ["TXN_REFUND_PENDING"]
    results = await asyncio.gather(
        do_refund(oid, online, 30000), do_refund(oid, online, 30000), return_exceptions=True
    )
    assert [r.code for r in results if isinstance(r, AppError)] == ["TXN_REFUND_TOO_MUCH"]
    assert (await _order(oid)).refunded_fen == 40000
    assert await _balance(user) == (0, 0)
    assert await _events("REFUND_ISSUED") == 2
    async with UnitOfWork() as s:
        logs = await s.scalars(select(AuditLog).where(AuditLog.action == "txn.refund"))
        assert {log.reason for log in logs} == {"多收退现金", "顾客要求"}
        assert (await orders.get_order(s, oid)).overpayment_pending_fen == 0
        assert not (await refunds.refund_options(s, oid)).options
    first = day - timedelta(days=1)
    days = (await report(first, await today())).days
    assert [d.collected for d in days] == [
        {"CASH": 10000},
        {"WECHAT": 30000},
        {"CASH": -10000, "WECHAT": -30000},
    ]
    assert all(d.revenue_fen == 0 for d in days)
    assert (await reconcile(first, "CASH", counted=10000)).internal_fen == 10000
    assert await blocked(user) == []


async def test_pending_then_failed_does_not_touch_other_wallet(monkeypatch: pytest.MonkeyPatch):
    user, oid, cash, online = await late_payment(existing=True)
    fake = FakeProvider()
    monkeypatch.setattr(refunds, "get_provider", lambda: fake)
    await do_refund(oid, cash, 10000)
    for outcome in ("FAILED", "SUCCEEDED"):
        await do_refund(oid, online, 30000)
        assert (await _order(oid)).refunded_fen == 10000
        assert "TXN_REFUND_PENDING" in await blocked(user)
        assert (await error(do_refund(oid, online, 30000))).code == "TXN_REFUND_TOO_MUCH"
        fake.results[fake.submitted[-1]] = outcome
        later(timedelta(minutes=3))
        async with UnitOfWork() as s:
            await refunds.sweep_pending(s)
        assert await _balance(user) == (30000, 3000)
    assert (await _order(oid)).refunded_fen == 40000
    assert await blocked(user) == ["MBR_WALLET_LEFT"]


async def test_credited_order_keeps_normal_refund_rules():
    user, oid, cash, _ = await late_payment(cash=30000)
    assert (await _order(oid)).status == "PAID"
    out = await do_refund(oid, cash, 10000)
    assert out.overpayment_pending_fen == 20000
    assert await _balance(user) == (20000, 2000)
