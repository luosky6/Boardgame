"""S51：退回多收的钱后按付清关单，不扣已到账的储值、会员卡和积分，也不减经营收入。"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.dbtools import grant_runtime
from app.mbr.models import Membership
from app.ses import service as ses
from app.ses.schemas import CloseSeatsIn
from app.txn.schemas import RefundIn
from app.txn.service import orders, pay, refunds, sales
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.iam.test_deletion import blocked
from tests.mbr.helpers import cfg, make_product, pay_offline, set_wallet
from tests.mbr.test_points import bal, rules
from tests.plt.helpers import client
from tests.ses.helpers import advance, customer, error, identity_code, register
from tests.ses.test_checkout import _session, _start, drain
from tests.txn.helpers import MANAGER, setup_pricing
from tests.txn.test_finance import report, today
from tests.txn.test_pay import _callback
from tests.txn.test_refund_sweep import FakeProvider, _order
from tests.txn.test_refunds import _balance, do_refund, redeem, voucher_type


def later(delta: timedelta) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + delta))


async def expired_online(pay_code: str, user: Principal) -> tuple[uuid.UUID, int]:
    """发起线上付款后超时关闭，回调还没到。"""
    async with UnitOfWork() as s:
        p = await pay.initiate(s, pay_code, user=user)
    later(timedelta(minutes=6))
    async with UnitOfWork() as s:
        await pay.settle_overdue(s, p.payment_id)
    return p.payment_id, p.amount_fen


async def _checkout(name: str = "alice", cash: int = 1000):  # type: ignore[no-untyped-def]
    """结账单应收 1200，收现金后线上 1200 迟到。"""
    ids = (await setup_pricing()).ids
    user = await customer(name)
    table = await register(ids["T001"], 1, [await identity_code(user)])
    advance(60)
    co = await _start([table.seats[0].id])
    online, total = await expired_online(co.order.pay_code, user)
    cash_id = (await pay_offline(co.order.id, cash)).payments[0].id
    assert await _callback(online, total)
    await drain()
    return user, table.id, co.order.id, total, cash_id, online


async def test_checkout_closes_after_excess_refunded():
    """S51-AC-01、05：只能退多收的 10 元；退完按付清关桌；收入、积分按应收 12 元算。"""
    user, table, oid, total, cash, online = await _checkout()
    await rules(enabled=True, visit_enabled=False)
    assert (await _order(oid)).status == "QUOTED"
    async with UnitOfWork() as s:
        opts = (await refunds.refund_options(s, oid)).options
    assert {(o.payment_id, o.refundable_fen, o.suggested_fen) for o in opts} == {
        (cash, 1000, 1000),
        (online, 1000, 1000),
    }
    assert (await error(do_refund(oid, online, total))).code == "TXN_REFUND_EXCESS_ONLY"
    assert (await do_refund(oid, cash, 400)).status == "QUOTED"
    assert (await error(do_refund(oid, online, 601))).code == "TXN_REFUND_EXCESS_ONLY"
    out = await do_refund(oid, cash, 600)
    assert (out.status, out.overpayment_pending_fen, out.overpay_state) == ("PAID", 0, None)
    await drain()
    seen = await _session(table)
    assert (seen.status, seen.seats[0].status) == ("RELEASED", "CLOSED")
    assert "TXN_REFUND_PENDING" not in await blocked(user)
    assert await bal(user) == total // 100
    day = (await report(await today())).days[0]
    assert day.collected == {"CASH": 0, "WECHAT": total}
    assert (day.revenue_fen, day.refund_fen) == (total, 0)
    # 关单后的正常退款照旧：减收入，收回积分
    await do_refund(oid, online, total)
    await drain()
    assert (await report(await today())).days[0].revenue_fen == 0
    assert await bal(user) == 0


async def test_checkout_waits_for_online_refund(monkeypatch: pytest.MonkeyPatch):
    """S51-AC-01：线上退款处理中不关单；失败后可以再退，成功后才关。"""
    _, table, oid, _, _, online = await _checkout()
    fake = FakeProvider()
    monkeypatch.setattr(refunds, "get_provider", lambda: fake)
    for outcome, status in (("FAILED", "QUOTED"), ("SUCCEEDED", "PAID")):
        await do_refund(oid, online, 1000)
        assert (await _order(oid)).status == "QUOTED"
        assert (await error(do_refund(oid, online, 1))).code == "TXN_REFUND_EXCESS_ONLY"
        fake.results[fake.submitted[-1]] = outcome
        later(timedelta(minutes=3))
        async with UnitOfWork() as s:
            await refunds.sweep_pending(s)
        assert (await _order(oid)).status == status
    await drain()
    assert (await _session(table)).status == "RELEASED"


async def refund_as_seen(order_id: uuid.UUID, payment_id: uuid.UUID, amount: int, seen: int):  # type: ignore[no-untyped-def]
    """和界面一样，带上打开退款时看到的多收金额。"""
    async with UnitOfWork() as s:
        rid = await refunds.refund(
            s,
            order_id,
            RefundIn(
                payment_id=payment_id, amount_fen=amount, reason="多收", expected_excess_fen=seen
            ),
            actor=MANAGER,
        )
    return await refunds.outcome(rid)


async def test_only_one_of_two_excess_refunds():
    """S51-AC-07：两人看到同一笔多收、同时去退，只成功一笔，不会多退。"""
    _, _, oid, total, cash, online = await _checkout()
    async with UnitOfWork() as s:
        seen = (await refunds.refund_options(s, oid)).excess_fen
    results = await asyncio.gather(
        refund_as_seen(oid, cash, 1000, seen),
        refund_as_seen(oid, online, 1000, seen),
        return_exceptions=True,
    )
    assert [r.code for r in results if isinstance(r, AppError)] == ["TXN_REFUND_CHANGED"]
    after = await _order(oid)
    assert (after.status, after.paid_fen - after.refunded_fen) == ("PAID", total)
    # 重新打开后看到没有多收了，这时再退就是正常退款
    async with UnitOfWork() as s:
        assert (await refunds.refund_options(s, oid)).excess_fen == 0
    await refund_as_seen(oid, online, 200, 0)
    assert (await _order(oid)).overpaid_refunded_fen == 1000


async def test_two_topup_refunds_one_after_another():
    """S51-AC-07：充值付了两次，两人先后各退一笔，后一笔被拦下，储值不变。"""
    await setup_pricing()
    user = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    async with UnitOfWork() as s:
        order = await sales.create_topup_order(s, 30000, user_id=None, actor=user)
    online, _ = await expired_online(order.pay_code, user)
    cash = (await pay_offline(order.id, 30000)).payments[0].id
    assert await _callback(online, 30000)
    await refund_as_seen(order.id, cash, 30000, 30000)
    late = await error(refund_as_seen(order.id, online, 30000, 30000))
    assert late.code == "TXN_REFUND_CHANGED"
    assert await _balance(user) == (30000, 3000)


async def test_voucher_larger_than_excess_is_not_offered():
    """S51 §2.4：团购券只能整张撤销，面额超过多收部分时不列出，也不能退。"""
    ids = (await setup_pricing()).ids
    user = await customer("alice")
    table = await register(ids["T001"], 1)
    advance(60)
    co = await _start([table.seats[0].id])
    online, total = await expired_online(co.order.pay_code, user)
    vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=1100)
    paid = await redeem(co.order.id, vt, "AB12")
    voucher = paid.payments[0]
    assert await _callback(online, total)
    async with UnitOfWork() as s:
        opts = (await refunds.refund_options(s, co.order.id)).options
    assert (total, voucher.amount_fen) == (1200, 1100)
    assert {(o.payment_id, o.refundable_fen) for o in opts} == {
        (online, 1100),
        (voucher.id, 1100),
    }
    assert (await do_refund(co.order.id, online, 100)).status == "QUOTED"
    async with UnitOfWork() as s:
        opts = (await refunds.refund_options(s, co.order.id)).options
    assert [o.payment_id for o in opts] == [online]
    assert (await error(do_refund(co.order.id, voucher.id, 1100))).code == "TXN_REFUND_EXCESS_ONLY"
    assert (await do_refund(co.order.id, online, 1000)).status == "PAID"


async def test_debt_is_cleared_after_excess_refunded():
    """S51-AC-02：欠款单多收，退差额后不再算欠款，也不拦注销；日报的补缴只算应收。"""
    ids = (await setup_pricing()).ids
    user = await customer("alice")
    table = await register(ids["T001"], 1, [await identity_code(user)])
    advance(60)
    async with UnitOfWork() as s:
        await ses.close_with_debt(
            s, CloseSeatsIn(seat_ids=[table.seats[0].id], reason="没结账走了"), actor=MANAGER
        )
    async with UnitOfWork() as s:
        debt = await orders.get_order(s, (await orders.list_debts(s, user.user_id))[0].id)
    online, total = await expired_online(debt.pay_code, user)
    cash = (await pay_offline(debt.id, 100)).payments[0].id
    assert await _callback(online, total)
    assert (await report(await today())).debt_outstanding_fen == 0
    async with client(MANAGER) as c:
        r = await c.get(f"/api/v1/txn/users/{user.user_id}/debts")
        assert r.json()["total_due_fen"] == 0
    assert {"TXN_DEBT", "TXN_REFUND_PENDING"} <= set(await blocked(user))
    assert (await do_refund(debt.id, cash, 100)).status == "PAID"
    assert not {"TXN_DEBT", "TXN_REFUND_PENDING"} & set(await blocked(user))
    day = (await report(await today())).days[0]
    assert (day.debt_repaid_fen, day.revenue_fen) == (total, total)


async def test_membership_survives_excess_refund():
    """S51-AC-04、05：会员卡付了两次，退一次不终止会员卡，摊销照常；再退才终止。"""
    await setup_pricing()
    user = await customer("alice")
    product = await make_product("M30", cfg(holiday="FREE"), price=9000)
    async with UnitOfWork() as s:
        order = await sales.create_membership_order(s, product.id, user_id=None, actor=user)
    online, _ = await expired_online(order.pay_code, user)
    cash = (await pay_offline(order.id, 9000)).payments[0].id
    assert await _callback(online, 9000)
    day = await today()
    assert (await report(day, day + timedelta(days=29))).total.membership_fen == 9000

    async def card() -> str:
        async with UnitOfWork() as s:
            return await s.scalar(
                select(Membership.status).where(Membership.source_order_id == order.id)
            )

    before = await card()
    async with UnitOfWork() as s:
        opts = (await refunds.refund_options(s, order.id)).options
    assert [o.suggested_fen for o in opts] == [9000, 9000]
    await do_refund(order.id, online, 9000)
    assert await card() == before
    out = await report(day, day + timedelta(days=29))
    assert [d.membership_fen for d in out.days] == [300] * 30
    assert out.total.membership_sales_fen == 9000
    await do_refund(order.id, cash, 9000)
    assert await card() != before


async def test_late_payment_after_full_refund():
    """S51-AC-06：充值入账后已全额退款，原线上付款又迟到：仍算待退，退的时候不扣储值。"""
    await setup_pricing()
    user = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    async with UnitOfWork() as s:
        order = await sales.create_topup_order(s, 30000, user_id=None, actor=user)
    online, _ = await expired_online(order.pay_code, user)
    cash = (await pay_offline(order.id, 30000)).payments[0].id
    await do_refund(order.id, cash, 30000)
    assert await _balance(user) == (0, 0)
    assert await _callback(online, 30000)
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, order.id)).overpayment_pending_fen == 30000
    assert "TXN_REFUND_PENDING" in await blocked(user)
    assert (await do_refund(order.id, online, 30000)).overpayment_pending_fen == 0
    assert await _balance(user) == (0, 0)
    assert await blocked(user) == []


@pytest.fixture
async def _regrant() -> AsyncIterator[None]:
    yield
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)


@pytest.mark.usefixtures("_regrant")
async def test_backfill_keeps_pending_amounts():
    """S51-AC-08：降到 0078 再升级，三种多收订单的待退金额和退款拆分不变。"""
    user, _, checkout, _, cash, _ = await _checkout()
    await do_refund(checkout, cash, 400)
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    ids = [checkout]
    for first in (10000, 30000):  # 没入账、已入账
        async with UnitOfWork() as s:
            order = await sales.create_topup_order(s, 30000, user_id=None, actor=user)
        online, _ = await expired_online(order.pay_code, user)
        paid = (await pay_offline(order.id, first)).payments[0].id
        assert await _callback(online, 30000)
        await do_refund(order.id, paid, 10000)
        ids.append(order.id)

    async def state() -> list[tuple[int, int, int]]:
        rows = [await _order(i) for i in ids]
        return [(o.overpayment_pending_fen, o.overpaid_refunded_fen, o.refunded_fen) for o in rows]

    before = await state()
    assert before == [(600, 400, 400), (30000, 10000, 10000), (20000, 10000, 10000)]
    await asyncio.to_thread(command.downgrade, alembic_config(), "0078")
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    assert await state() == before
