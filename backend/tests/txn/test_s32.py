"""S32 退款先提交再调平台（AC-02~05）、发起支付（AC-06、07）。"""

import asyncio
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.iam.models import WechatIdentity
from app.main import app as _app  # noqa: F401 — 登记全部定时任务和事件订阅
from app.mbr.service import wallet
from app.plt.models import AuditLog, IdempotencyRecord, Outbox
from app.plt.service import scheduler
from app.txn.adapters.pay import (
    MockPayProvider,
    Notification,
    PayRequest,
    RefundRequest,
    RefundResult,
)
from app.txn.models import Payment, Refund, SalesOrder
from app.txn.schemas import RefundIn
from app.txn.service import pay, refunds, sales
from tests.mbr.helpers import quote, set_wallet
from tests.plt.helpers import client
from tests.ses.helpers import customer, error
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback


class Provider(MockPayProvider):
    """记录每次调用；调用退款时用另一个连接看退款记录是否已经提交。"""

    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.refunds: list[tuple[str, str | None]] = []  # 退款编号、当时库里的状态
        self.result = "SUCCEEDED"
        self.known: set[str] = set()
        self.created: list[PayRequest] = []
        self.closed: list[str] = []
        self.paid: dict[str, int] = {}
        self.broken = False
        self.delay = 0.0

    def refund(self, req: RefundRequest) -> RefundResult:
        seen = asyncio.run_coroutine_threadsafe(self._status(req.refund_id), self.loop).result(5)
        self.refunds.append((req.refund_id, seen))
        self.known.add(req.refund_id)
        return RefundResult(self.result, None)

    async def _status(self, refund_id: str) -> str | None:
        async with UnitOfWork() as s:
            return await s.scalar(select(Refund.status).where(Refund.id == uuid.UUID(refund_id)))

    def query_refund(self, refund_id: str) -> RefundResult | None:
        return RefundResult("SUCCEEDED", None) if refund_id in self.known else None

    def create(self, req: PayRequest) -> dict[str, str]:
        time.sleep(self.delay)
        self.created.append(req)
        return super().create(req)

    def query(self, payment_id: str) -> Notification | None:
        if self.broken:
            raise RuntimeError("平台超时")
        if payment_id in self.paid:
            return Notification(payment_id, f"wx_{payment_id}", self.paid[payment_id], True)
        return None

    def close(self, payment_id: str) -> bool:
        self.closed.append(payment_id)
        return True


@pytest.fixture
async def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    fake = Provider()
    monkeypatch.setattr(refunds, "get_provider", lambda: fake)
    monkeypatch.setattr(pay, "get_provider", lambda: fake)
    return fake


async def _order(name: str = "alice"):  # type: ignore[no-untyped-def]
    t = await setup_pricing()
    return await customer(name), await quote(item(t.ids["T001"], 300))


async def _paid():  # type: ignore[no-untyped-def]
    user, o = await _order()
    async with UnitOfWork() as s:
        init = await pay.initiate(s, o.pay_code, user=user)
    assert await _callback(init.payment_id, o.total_fen)
    return o, init.payment_id


async def _post_refund(oid: uuid.UUID, pid: uuid.UUID, key: str = "k", amount: int = 1000):  # type: ignore[no-untyped-def]
    async with client(MANAGER) as c:
        return await c.post(
            f"/api/v1/txn/orders/{oid}/refunds",
            json={"payment_id": str(pid), "amount_fen": amount, "reason": "顾客要求"},
            headers={"Idempotency-Key": key},
        )


async def _run(name: str) -> None:
    job = next(j for j in scheduler.registered_jobs() if j.name == name)
    assert await scheduler.run_job_once(job)


async def test_committed_before_provider_and_replay(provider: Provider) -> None:
    """AC-02、AC-03：平台被调用时记录已提交；接口直接返回已退款；重放不再调平台。"""
    o, pid = await _paid()
    for _ in range(2):
        r = await _post_refund(o.id, pid)
        assert r.status_code == 200, r.text
        assert r.json()["refunded_fen"] == 1000
        assert [x["status"] for x in r.json()["refunds"]] == ["SUCCEEDED"]
    assert [seen for _, seen in provider.refunds] == ["PENDING"]
    async with UnitOfWork() as s:
        env = (
            await s.scalars(select(Outbox.envelope).where(Outbox.event_type == "REFUND_ISSUED"))
        ).one()
    assert env["actor"]["id"] == MANAGER.actor_id  # 仍记为发起退款的人


async def test_rollback_never_calls_provider(provider: Provider) -> None:
    """AC-02：事务或保存点回滚，平台没有被调用。"""
    o, pid = await _paid()
    data = RefundIn(payment_id=pid, amount_fen=1000, reason="x")
    with pytest.raises(RuntimeError):
        async with UnitOfWork() as s:
            await refunds.refund(s, o.id, data, actor=MANAGER)
            raise RuntimeError("提交前失败")
    async with UnitOfWork() as s:
        with pytest.raises(RuntimeError):
            async with s.begin_nested():
                await refunds.refund(s, o.id, data, actor=MANAGER)
                raise RuntimeError("保存点回滚")
    assert provider.refunds == []


async def test_rejected_restores_topup(provider: Provider) -> None:
    """AC-04：充值退款被拒绝：接口报错，余额恢复；用同一个键重试仍报错，不再调平台。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    async with UnitOfWork() as s:
        o = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    async with UnitOfWork() as s:
        init = await pay.initiate(s, o.pay_code, user=alice)
    assert await _callback(init.payment_id, 30000)
    provider.result = "FAILED"
    for _ in range(2):
        r = await _post_refund(o.id, init.payment_id, amount=10000)
        assert (r.status_code, r.json()["code"]) == (409, "TXN_REFUND_FAILED")
    assert len(provider.refunds) == 1
    async with UnitOfWork() as s:
        w = await wallet.balance(s, alice.user_id)
        assert (w.principal_fen, w.bonus_fen) == (30000, 3000)
        assert (await refunds.refund_options(s, o.id)).options[0].refundable_fen == 30000
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "txn.refund"))


async def test_crash_after_commit_is_picked_up(
    provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-05：提交后进程中断，定时任务用同一个编号补交，只退一次。"""
    o, pid = await _paid()

    async def crash(*_: object) -> None:
        return None

    with monkeypatch.context() as m:
        m.setattr(refunds, "_submit", crash)
        r = await _post_refund(o.id, pid)
    assert r.json()["refunds"][0]["status"] == "PENDING"
    assert provider.refunds == []
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=2)))
    await _run("txn.refund.sweep")
    assert [rid for rid, _ in provider.refunds] == [r.json()["refunds"][0]["id"]]
    again = await _post_refund(o.id, pid)  # 重放返回最新结果
    assert again.json()["refunds"][0]["status"] == "SUCCEEDED"
    assert again.json()["refunded_fen"] == 1000 and len(provider.refunds) == 1


async def test_sweep_skips_refund_settled_after_listing(
    provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """定时任务读出列表之后，前面一笔还在问平台时，后面一笔已判失败：不能再提交给平台。"""
    o, pid = await _paid()

    async def crash(*_: object) -> None:
        return None

    with monkeypatch.context() as m:
        m.setattr(refunds, "_submit", crash)
        await _post_refund(o.id, pid, "a", 1000)
        clock.set_clock(clock.FrozenClock(clock.now() + timedelta(seconds=1)))
        r = await _post_refund(o.id, pid, "b", 500)
    first, second = (x["id"] for x in sorted(r.json()["refunds"], key=lambda x: -x["amount_fen"]))
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=3)))
    ask = refunds._ask
    asked: list[str] = []

    async def slow(req: RefundRequest) -> RefundResult:
        asked.append(req.refund_id)
        async with UnitOfWork() as s:
            await refunds.settle_pending(s, uuid.UUID(second), RefundResult("FAILED", None))
        return await ask(req)

    monkeypatch.setattr(refunds, "_ask", slow)
    await _run("txn.refund.sweep")
    assert asked == [first]
    assert [rid for rid, _ in provider.refunds] == [first]
    # 万一平台后来说成功：不改账，但要留下错误日志
    errors: list[str] = []
    monkeypatch.setattr(refunds.logger, "error", lambda msg, **_: errors.append(msg))
    async with UnitOfWork() as s:
        await refunds.settle_pending(s, uuid.UUID(second), RefundResult("SUCCEEDED", None))
        assert (await s.get(Refund, uuid.UUID(second))).status == "FAILED"  # type: ignore[union-attr]
    assert len(errors) == 1 and "需人工核对" in errors[0]


async def test_concurrent_same_key(provider: Provider) -> None:
    """同一个幂等键同时来两个请求：只有一笔退款，平台只被调用一次。"""
    o, pid = await _paid()
    rs = await asyncio.gather(_post_refund(o.id, pid), _post_refund(o.id, pid))
    assert [r.status_code for r in rs] == [200, 200]
    assert len({r.json()["refunds"][0]["id"] for r in rs}) == 1
    assert len(provider.refunds) == 1


async def test_replay_of_old_idempotency_record(provider: Provider) -> None:
    """S32 之前存的幂等记录是整张订单：原样返回。"""
    o, pid = await _paid()
    await _post_refund(o.id, pid)
    async with UnitOfWork() as s:
        rec = (
            await s.scalars(
                select(IdempotencyRecord).where(IdempotencyRecord.scope.like("txn.refund:%"))
            )
        ).one()
        rec.response_body = {"id": "old-order"}
    r = await _post_refund(o.id, pid)
    assert (r.status_code, r.json()) == (200, {"id": "old-order"})


async def test_openid_and_slow_provider(provider: Provider) -> None:
    """AC-06：适配器收到付款人 openid；平台慢的时候事件循环不停。"""
    alice, o = await _order()
    provider.delay = 0.5
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.02)
            ticks += 1

    t = asyncio.create_task(tick())
    async with client(alice) as c:
        r = await c.post(f"/api/v1/txn/pay/{o.pay_code}/wechat", headers={"Idempotency-Key": "a"})
    t.cancel()
    assert r.status_code == 200 and ticks > 10
    req = provider.created[0]
    async with UnitOfWork() as s:
        openid = await s.scalar(
            select(WechatIdentity.openid).where(WechatIdentity.user_id == alice.user_id)
        )
    assert openid and req.payer_openid == openid
    assert req.payer_openid not in repr(req)


@pytest.mark.parametrize("case", ["unpaid", "paid", "broken"])
async def test_expired_payment_settled_first(provider: Provider, case: str) -> None:
    """AC-07：过期的旧支付先查单、关单，再决定开不开新的。"""
    alice, o = await _order()

    async def start(key: str):  # type: ignore[no-untyped-def]
        async with client(alice) as c:
            return await c.post(
                f"/api/v1/txn/pay/{o.pay_code}/wechat", headers={"Idempotency-Key": key}
            )

    # 报价比支付活得久，才能重新发起
    async with UnitOfWork() as s:
        row = await s.get(SalesOrder, o.id)
        assert row is not None
        row.quote_expires_at = clock.now() + timedelta(hours=1)
    old = (await start("a")).json()["payment_id"]
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=20)))
    provider.paid = {old: o.total_fen} if case == "paid" else {}
    provider.broken = case == "broken"
    r = await start("b")
    async with UnitOfWork() as s:
        status = dict((await s.execute(select(Payment.id, Payment.status))).all())
        order = await s.get(SalesOrder, o.id)
    assert order is not None
    if case == "unpaid":
        new = r.json()["payment_id"]
        assert provider.closed == [old]
        assert status == {uuid.UUID(old): "CLOSED", uuid.UUID(new): "INITIATED"}
    elif case == "paid":
        assert r.status_code == 409 and status == {uuid.UUID(old): "CONFIRMED"}
        assert (order.status, order.paid_fen) == ("PAID", o.total_fen)
    else:
        assert (r.status_code, r.json()["code"]) == (409, "TXN_PAYMENT_UNSETTLED")
        assert status == {uuid.UUID(old): "INITIATED"} and len(provider.created) == 1


async def test_stranger_cannot_settle(provider: Provider) -> None:
    """不是付款人：按订单不存在处理，不触发查单、关单。"""
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    await set_wallet(tiers=[{"amount_fen": 10000, "bonus_fen": 0}])
    async with UnitOfWork() as s:
        o = await sales.create_topup_order(s, 10000, user_id=None, actor=alice)
    async with UnitOfWork() as s:
        await pay.initiate(s, o.pay_code, user=alice)
    async with UnitOfWork() as s:
        (await s.scalars(select(Payment))).one().expires_at = clock.now() - timedelta(seconds=1)
    provider.broken = True
    async with client(bob) as c:
        r = await c.post(f"/api/v1/txn/pay/{o.pay_code}/wechat", headers={"Idempotency-Key": "z"})
    assert r.status_code == 404 and provider.closed == []


async def test_initiate_alone_never_closes_locally(provider: Provider) -> None:
    alice, o = await _order()
    async with UnitOfWork() as s:
        await pay.initiate(s, o.pay_code, user=alice)
    async with UnitOfWork() as s:
        row = (await s.scalars(select(Payment))).one()
        row.expires_at = clock.now() - timedelta(seconds=1)
    async with UnitOfWork() as s:
        assert (await error(pay.initiate(s, o.pay_code, user=alice))).code == (
            "TXN_PAYMENT_UNSETTLED"
        )
