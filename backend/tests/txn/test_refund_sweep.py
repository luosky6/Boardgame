"""S28e 退款"处理中"的收尾（AC-04~08）和点单数量上限（AC-01）。"""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.main import app as _app  # noqa: F401 — 登记全部定时任务和事件订阅
from app.mbr.models import Membership, WalletLedger
from app.mbr.service import wallet
from app.ops.models import ExceptionCase
from app.plt.dispatcher import Dispatcher
from app.plt.models import Outbox
from app.plt.service import scheduler
from app.txn.adapters.pay import MockPayProvider, RefundRequest, RefundResult
from app.txn.models import Refund, SalesOrder
from app.txn.schemas import TxnSettings
from app.txn.service import pay, refunds, sales
from app.txn.service import settings as txn_settings
from tests.mbr.helpers import cfg, make_product, quote, set_wallet
from tests.ses.helpers import customer, error
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_catalog import make_catalog, order_for_seat
from tests.txn.test_pay import _callback
from tests.txn.test_refunds import do_refund


class FakeProvider(MockPayProvider):
    """默认受理后处理中；结果由测试指定。"""

    def __init__(self) -> None:
        self.results: dict[str, str] = {}
        self.submitted: list[str] = []
        self.queried: list[str] = []
        self.timeout = False  # 申请时超时，平台没有收到
        self.broken: set[str] = set()  # 查询报错

    def refund(self, req: RefundRequest) -> RefundResult:
        self.submitted.append(req.refund_id)
        if self.timeout:
            raise TimeoutError("平台超时")
        self.results.setdefault(req.refund_id, "PENDING")
        return RefundResult(self.results[req.refund_id], f"wx_{req.refund_id[:8]}")

    def query_refund(self, refund_id: str) -> RefundResult | None:
        self.queried.append(refund_id)
        if refund_id in self.broken:
            raise RuntimeError("平台报错")
        if refund_id not in self.results:
            return None
        return RefundResult(self.results[refund_id], f"wx_{refund_id[:8]}")


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider()
    monkeypatch.setattr(refunds, "get_provider", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def _frozen() -> None:
    clock.set_clock(clock.FrozenClock(clock.now()))


def _later(minutes: float) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=minutes)))


async def _run_job() -> None:
    job = next((j for j in scheduler.registered_jobs() if j.name == "txn.refund.sweep"), None)
    assert job is not None, "没有登记 txn.refund.sweep"
    assert await scheduler.run_job_once(job)


async def _paid_order(name: str = "alice", minutes: int = 300) -> tuple[uuid.UUID, uuid.UUID, int]:
    """微信付清的结账单。返回（订单、支付、金额）。"""
    t = await setup_pricing()
    user = await customer(name)
    o = await quote(item(t.ids["T001"], minutes))
    async with UnitOfWork() as s:
        init = await pay.initiate(s, o.pay_code, user=user)
    assert await _callback(init.payment_id, o.total_fen)
    return o.id, init.payment_id, o.total_fen


async def _pay_wechat(order, user) -> uuid.UUID:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        init = await pay.initiate(s, order.pay_code, user=user)
    assert await _callback(init.payment_id, order.total_fen)
    return init.payment_id


async def _refund(rid: uuid.UUID) -> Refund:
    async with UnitOfWork() as s:
        return (await s.execute(select(Refund).where(Refund.id == rid))).scalar_one()


async def _order(oid: uuid.UUID) -> SalesOrder:
    async with UnitOfWork() as s:
        return (await s.execute(select(SalesOrder).where(SalesOrder.id == oid))).scalar_one()


async def _events(type_: str) -> int:
    async with UnitOfWork() as s:
        return len(list(await s.scalars(select(Outbox.id).where(Outbox.event_type == type_))))


async def test_pending_then_succeeded(provider: FakeProvider):
    """AC-04：处理中不入账但占用可退金额；查到成功后全部入账，再执行一次没有变化。"""
    oid, pid, total = await _paid_order()
    out = await do_refund(oid, pid, 2000)
    r = out.refunds[0]
    assert (r.status, r.completed_at, out.refunded_fen) == ("PENDING", None, 0)
    async with UnitOfWork() as s:
        opts = await refunds.refund_options(s, oid)
    assert opts.options[0].refundable_fen == total - 2000
    assert (await error(do_refund(oid, pid, total))).code == "TXN_REFUND_TOO_MUCH"
    assert await _events("REFUND_ISSUED") == 0

    provider.queried.clear()
    await _run_job()  # 刚发起的由提交流程处理，定时任务不碰（S32）
    assert provider.queried == []
    _later(2)
    await _run_job()  # 平台还在处理
    assert (await _refund(r.id)).status == "PENDING"
    provider.results[str(r.id)] = "SUCCEEDED"
    for _ in range(2):
        _later(1)
        await _run_job()
        done = await _refund(r.id)
        assert done.status == "SUCCEEDED" and done.completed_at is not None
        assert (await _order(oid)).refunded_fen == 2000
        assert await _events("REFUND_ISSUED") == 1
    assert provider.submitted == [str(r.id)]


async def test_timeout_resubmits_with_same_id(provider: FakeProvider):
    """AC-05：申请时超时 → 处理中；平台没有这笔 → 用同一个编号重新提交。"""
    oid, pid, _ = await _paid_order()
    provider.timeout = True
    r = (await do_refund(oid, pid, 1000)).refunds[0]
    assert r.status == "PENDING"
    provider.timeout = False
    _later(2)
    await _run_job()
    assert provider.submitted == [str(r.id), str(r.id)]
    provider.results[str(r.id)] = "SUCCEEDED"
    _later(1)
    await _run_job()
    assert (await _refund(r.id)).status == "SUCCEEDED"


async def test_rejected_at_once_changes_nothing(provider: FakeProvider, monkeypatch):  # type: ignore[no-untyped-def]
    """S32-AC-04：平台明确拒绝 → 记为失败，可退金额恢复，报"退款失败"异常。"""
    oid, pid, total = await _paid_order()
    monkeypatch.setattr(provider, "refund", lambda _req: RefundResult("FAILED", None))
    assert (await error(do_refund(oid, pid, 1000))).code == "TXN_REFUND_FAILED"
    async with UnitOfWork() as s:
        assert (await refunds.refund_options(s, oid)).options[0].refundable_fen == total
        assert (await s.execute(select(Refund.status))).scalar_one() == "FAILED"
    await Dispatcher(Settings()).drain()
    async with UnitOfWork() as s:
        assert (await s.execute(select(ExceptionCase.type))).scalar_one() == "REFUND_FAILED"


async def test_topup_refund_failed_restores_wallet(provider: FakeProvider):
    """AC-06：处理中时余额已扣；失败后恢复原值，流水只追加，报异常，可以重新退。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])

    async def balance() -> tuple[int, int]:
        async with UnitOfWork() as s:
            w = await wallet.balance(s, alice.user_id)
        return w.principal_fen, w.bonus_fen

    async with UnitOfWork() as s:
        o = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    pid = await _pay_wechat(o, alice)
    assert await balance() == (30000, 3000)
    r = (await do_refund(o.id, pid, 10000)).refunds[0]
    assert r.status == "PENDING" and await balance() == (20000, 2000)
    async with UnitOfWork() as s:
        before = set(await s.scalars(select(WalletLedger.id)))

    provider.results[str(r.id)] = "FAILED"
    _later(2)
    await _run_job()
    assert (await _refund(r.id)).status == "FAILED"
    assert await balance() == (30000, 3000)
    async with UnitOfWork() as s:
        rows = list(await s.scalars(select(WalletLedger)))
    assert before < {x.id for x in rows}
    assert sorted(x.amount_fen for x in rows if x.id not in before) == [1000, 10000]
    assert (await _order(o.id)).refunded_fen == 0 and await _events("REFUND_ISSUED") == 0

    await Dispatcher(Settings()).drain()
    async with UnitOfWork() as s:
        case = (await s.execute(select(ExceptionCase))).scalar_one()
    assert (case.type, case.ref_id, case.amount_fen, case.status) == (
        "REFUND_FAILED",
        r.id,
        10000,
        "OPEN",
    )
    again = await do_refund(o.id, pid, 10000)
    assert {x.status for x in again.refunds} == {"FAILED", "PENDING"}
    assert await balance() == (20000, 2000)


async def test_membership_ends_only_when_refunded(provider: FakeProvider):
    """AC-07：处理中和失败时会员卡仍有效，成功后才终止。"""
    await setup_pricing()
    alice = await customer("alice")
    p = await make_product("M30", cfg(holiday="FREE"), price=9000)
    async with UnitOfWork() as s:
        o = await sales.create_membership_order(s, p.id, user_id=None, actor=alice)
    pid = await _pay_wechat(o, alice)

    async def status() -> str:
        async with UnitOfWork() as s:
            return (await s.execute(select(Membership.status))).scalar_one()

    for result, expect in (("FAILED", "ACTIVE"), ("SUCCEEDED", "REFUNDED")):
        out = await do_refund(o.id, pid, 9000)
        r = next(x for x in out.refunds if x.status == "PENDING")
        assert await status() == "ACTIVE"
        provider.results[str(r.id)] = result
        _later(2)
        await _run_job()
        assert await status() == expect


async def test_old_ones_are_checked_less_often(provider: FakeProvider):
    """AC-08：超过 1 小时的每 30 分钟查一次；一笔查询出错不影响其他笔。"""
    oid, pid, _ = await _paid_order()
    bad = (await do_refund(oid, pid, 1000)).refunds[0]
    good = next(x for x in (await do_refund(oid, pid, 500)).refunds if x.id != bad.id)
    provider.broken = {str(bad.id)}
    provider.results[str(good.id)] = "SUCCEEDED"
    _later(2)
    await _run_job()
    assert (await _refund(good.id)).status == "SUCCEEDED"
    assert (await _refund(bad.id)).status == "PENDING"

    provider.queried.clear()
    _later(61)
    await _run_job()  # 距上次 61 分钟
    _later(5)
    await _run_job()
    _later(20)
    await _run_job()
    assert provider.queried == [str(bad.id)]
    _later(6)
    await _run_job()  # 距上次 31 分钟
    assert provider.queried == [str(bad.id)] * 2


async def test_more_than_99_of_one_product():
    """AC-01：上限设为 999 后点 150 件成功；超过上限仍被拒绝。"""
    cat = await make_catalog()
    async with UnitOfWork() as s:
        await txn_settings.put_settings(s, TxnSettings(cart_qty_max=999), actor=MANAGER)
    await order_for_seat(uuid.uuid4(), None, (cat["cola"], 150))
    async with UnitOfWork() as s:
        await txn_settings.put_settings(s, TxnSettings(cart_qty_max=200), actor=MANAGER)
    e = await error(order_for_seat(uuid.uuid4(), None, (cat["cola"], 201)))
    assert e.code == "TXN_QTY_LIMIT"
