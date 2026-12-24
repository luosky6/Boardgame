"""S28a 支付超时关闭（txn.payment.sweep）与加锁顺序：S28a-AC-01~05、07。

押金场景（S28a-AC-06）在 tests/rsv/test_reservations.py、tests/gam/test_rentals.py。
"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.main import app as _app  # noqa: F401 — 登记全部定时任务和事件订阅
from app.ops.models import ExceptionCase
from app.plt.dispatcher import Dispatcher
from app.plt.service import scheduler
from app.ses import service as ses
from app.ses.schemas import CheckoutIn
from app.txn.adapters.pay import MockPayProvider, Notification, mock_provider
from app.txn.models import Payment, SalesOrder
from app.txn.schemas import OfflinePaymentIn, PayInitOut
from app.txn.service import orders, pay
from tests.ses.helpers import CLERK, customer, error, register
from tests.txn.helpers import CASHIER, item, setup_pricing


class FakeProvider(MockPayProvider):
    """可以指定查单、关单结果的模拟平台。"""

    def __init__(self) -> None:
        self.paid: dict[str, int] = {}  # 支付 ID → 平台收到的金额
        self.paid_on_close: dict[str, int] = {}  # 关单时才发现已支付
        self.broken: set[str] = set()  # 查单报错
        self.queried: list[str] = []
        self.closed: list[str] = []

    def query(self, payment_id: str) -> Notification | None:
        self.queried.append(payment_id)
        if payment_id in self.broken:
            raise RuntimeError("平台超时")
        if payment_id not in self.paid:
            return None
        return Notification(payment_id, f"wx_{payment_id}", self.paid[payment_id], True)

    def close(self, payment_id: str) -> bool:
        if payment_id in self.paid_on_close:
            self.paid[payment_id] = self.paid_on_close[payment_id]
            return False
        self.closed.append(payment_id)
        return True


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider()
    monkeypatch.setattr(pay, "get_provider", lambda: fake)
    return fake


async def _paying(name: str = "alice", table: str = "T001") -> tuple[uuid.UUID, str, PayInitOut]:
    """一张报价单，顾客已发起支付。返回（订单 ID、订单码、支付）。"""
    user = await customer(name)
    async with UnitOfWork() as s:
        t = await ses_table(table)
        o = await orders.quote(s, checkout_id=uuid.uuid4(), items=[item(t, 100)], actor=CASHIER)
    async with UnitOfWork() as s:
        return o.id, o.pay_code, await pay.initiate(s, o.pay_code, user=user)


_tables: dict[str, uuid.UUID] = {}


async def ses_table(code: str) -> uuid.UUID:
    return _tables[code]


@pytest.fixture(autouse=True)
async def _pricing() -> None:
    _tables.clear()
    _tables.update((await setup_pricing()).ids)


def _later(minutes: float) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=minutes)))


async def _run_job() -> None:
    job = next((j for j in scheduler.registered_jobs() if j.name == "txn.payment.sweep"), None)
    assert job is not None, "没有登记 txn.payment.sweep"
    assert await scheduler.run_job_once(job)


async def _payment(pid: uuid.UUID) -> Payment:
    async with UnitOfWork() as s:
        return (await s.execute(select(Payment).where(Payment.id == pid))).scalar_one()


async def _order(oid: uuid.UUID) -> SalesOrder:
    async with UnitOfWork() as s:
        return (await s.execute(select(SalesOrder).where(SalesOrder.id == oid))).scalar_one()


async def _callback(pid: uuid.UUID, amount: int) -> bool:
    headers, body = mock_provider().build_notification(str(pid), amount)
    async with UnitOfWork() as s:
        return await pay.handle_callback(s, headers, body)


async def _cases() -> list[tuple[str, str]]:
    await Dispatcher(Settings()).drain()
    async with UnitOfWork() as s:
        rows = await s.scalars(select(ExceptionCase).order_by(ExceptionCase.opened_at))
        return [(c.type, c.status) for c in rows]


async def test_abandoned_payment_released_and_checkout_recovers(provider: FakeProvider) -> None:
    """S28a-AC-01：顾客发起支付后离开；任务关闭支付，店员能重新报价并收款，桌位释放。"""
    alice = await customer("alice")
    out = await register(_tables["T001"], 1)
    async with UnitOfWork() as s:
        co = await ses.start_checkout(
            s, CheckoutIn(seat_ids=[x.id for x in out.seats]), actor=CLERK
        )
    async with UnitOfWork() as s:
        p = await pay.initiate(s, co.order.pay_code, user=alice)
    _later(60 * 3)
    async with UnitOfWork() as s:
        assert (await error(ses.renew_quote(s, co.id, actor=CLERK))).code == (
            "SES_CHECKOUT_HAS_PAYMENT"
        )

    await _run_job()
    assert (await _payment(p.payment_id)).status == "CLOSED"
    assert provider.closed == [str(p.payment_id)]  # 平台那边也关了单

    async with UnitOfWork() as s:
        again = await ses.renew_quote(s, co.id, actor=CLERK)
    async with UnitOfWork() as s:
        paid = await orders.record_offline_payment(
            s,
            again.order.id,
            OfflinePaymentIn(channel="CASH", amount_fen=again.order.total_fen),
            actor=CASHIER,
        )
    assert paid.status == "PAID"


async def test_abandoned_payment_then_cancel_checkout(provider: FakeProvider) -> None:
    """S28a-AC-01：关闭后也能取消结账。"""
    alice = await customer("alice")
    out = await register(_tables["T001"], 1)
    async with UnitOfWork() as s:
        co = await ses.start_checkout(
            s, CheckoutIn(seat_ids=[x.id for x in out.seats]), actor=CLERK
        )
    async with UnitOfWork() as s:
        await pay.initiate(s, co.order.pay_code, user=alice)
    _later(6)
    await _run_job()
    async with UnitOfWork() as s:
        assert (await ses.cancel_checkout(s, co.id, actor=CLERK)).status == "CANCELLED"


async def test_paid_but_callback_lost(provider: FakeProvider) -> None:
    """S28a-AC-02：平台已收款、回调丢了 → 任务入账一次，之后的回调不重复入账。"""
    oid, _, p = await _paying()
    provider.paid[str(p.payment_id)] = p.amount_fen
    _later(6)
    await _run_job()
    o = await _order(oid)
    assert (o.status, o.paid_fen) == ("PAID", p.amount_fen)
    assert (await _payment(p.payment_id)).status == "CONFIRMED"
    assert provider.closed == []
    assert await _callback(p.payment_id, p.amount_fen)
    assert (await _order(oid)).paid_fen == p.amount_fen


async def test_paid_found_when_closing(provider: FakeProvider) -> None:
    """规格 §3 第 4 条：查单时还没付，关单时平台说已支付 → 按已支付入账。"""
    oid, _, p = await _paying()
    provider.paid_on_close[str(p.payment_id)] = p.amount_fen
    _later(6)
    await _run_job()
    assert (await _order(oid)).status == "PAID"


async def test_provider_error_keeps_payment_and_others_continue(provider: FakeProvider) -> None:
    """S28a-AC-03：查单报错的保持进行中，不影响同一批的其他支付；下次再试。"""
    _, _, bad = await _paying("alice")
    _, _, good = await _paying("bob")
    provider.broken.add(str(bad.payment_id))
    _later(6)
    await _run_job()
    assert (await _payment(bad.payment_id)).status == "INITIATED"
    assert (await _payment(good.payment_id)).status == "CLOSED"
    provider.broken.clear()
    _later(1)
    await _run_job()
    assert (await _payment(bad.payment_id)).status == "CLOSED"


async def test_amount_mismatch_reported_once(provider: FakeProvider) -> None:
    """平台收到的金额不对：不入账，只报一次异常，订单不再卡住。"""
    oid, _, p = await _paying()
    provider.paid[str(p.payment_id)] = p.amount_fen - 1
    _later(6)
    await _run_job()
    _later(1)
    await _run_job()
    assert (await _payment(p.payment_id)).status == "FAILED"
    assert (await _order(oid)).paid_fen == 0
    assert provider.queried == [str(p.payment_id)]
    assert await _cases() == [("PAYMENT_MISMATCH", "OPEN")]


async def test_not_overdue_untouched(provider: FakeProvider) -> None:
    """S28a-AC-05：没到超时时间不处理，仍然挡住作废。"""
    oid, _, p = await _paying()
    _later(4)
    await _run_job()
    assert provider.queried == []
    assert (await _payment(p.payment_id)).status == "INITIATED"
    async with UnitOfWork() as s:
        e = await error(orders.void_order(s, oid, actor=CASHIER, reason="x"))
    assert e.code == "TXN_ORDER_HAS_PAYMENT"


@pytest.mark.parametrize("other", ["callback", "status", "sweep"])
async def test_lock_order_no_deadlock(provider: FakeProvider, other: str) -> None:
    """S28a-AC-04：重新发起支付时，回调 / 结果页查询 / 定时任务同时处理同一笔，不死锁。

    A 先锁订单（initiate 的第一步），B 启动，A 再继续 initiate 去锁支付。
    """
    oid, code, p = await _paying()
    alice = await customer("alice")
    if other != "callback":
        provider.paid[str(p.payment_id)] = p.amount_fen
        _later(6)

    async def side_b() -> None:
        if other == "callback":
            assert await _callback(p.payment_id, p.amount_fen)
        elif other == "status":
            async with UnitOfWork() as s:
                await pay.payment_status(s, p.payment_id, user=alice)
        else:
            await _run_job()

    async with UnitOfWork() as s:
        await s.execute(select(SalesOrder.id).where(SalesOrder.id == oid).with_for_update())
        b = asyncio.create_task(side_b())
        await asyncio.sleep(0.5)
        if other == "callback":
            await pay.initiate(s, code, user=alice)
        else:  # 旧支付过期还没处理完：拒绝，不在本地直接关掉（S32 §4）
            e = await error(pay.initiate(s, code, user=alice))
            assert e.code == "TXN_PAYMENT_UNSETTLED"
    await asyncio.wait_for(b, 10)

    o = await _order(oid)
    assert (o.status, o.paid_fen) == ("PAID", p.amount_fen)  # 只入账一次


@pytest.mark.parametrize("voided", [False, True])
async def test_late_success_after_close(provider: FakeProvider, voided: bool) -> None:
    """S28a-AC-07：任务关闭之后平台又回调成功：照常入账；订单已作废的标记多付并报异常。"""
    oid, _, p = await _paying()
    _later(6)
    await _run_job()
    assert (await _payment(p.payment_id)).status == "CLOSED"
    if voided:
        async with UnitOfWork() as s:
            await orders.void_order(s, oid, actor=CASHIER, reason="取消")
    assert await _callback(p.payment_id, p.amount_fen)
    o = await _order(oid)
    assert o.paid_fen == p.amount_fen
    assert (o.status, o.overpaid) == (("VOIDED", True) if voided else ("PAID", False))
    assert await _cases() == ([("PAID_ON_VOID", "OPEN")] if voided else [])
