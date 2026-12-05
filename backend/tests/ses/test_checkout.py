"""S5a 结账（SES-07、SES-08）：S5a-AC-02~05、08、09、12，以及换桌分段计费和 QUOTED 限制。"""

import asyncio
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.plt.dispatcher import Dispatcher
from app.plt.models import AuditLog
from app.ses import service
from app.ses.schemas import CheckoutIn, CloseSeatsIn, EndOverride, MoveIn
from app.txn.schemas import AdjustIn, OfflinePaymentIn
from app.txn.service import orders, pay
from tests.ses.helpers import (
    CLERK,
    advance,
    by_label,
    customer,
    error,
    identity_code,
    outcome,
    register,
    self_bind,
)
from tests.txn.helpers import HOURLY, MANAGER, setup_pricing
from tests.txn.test_pay import _callback


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def _start(seat_ids, overrides=(), actor=CLERK):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.start_checkout(
            s, CheckoutIn(seat_ids=list(seat_ids), end_overrides=list(overrides)), actor=actor
        )


async def _cash(order_id: uuid.UUID, amount: int):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await orders.record_offline_payment(
            s, order_id, OfflinePaymentIn(channel="CASH", amount_fen=amount), actor=CLERK
        )


async def _session(session_id: uuid.UUID):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.get_session(s, session_id)


async def test_cross_table_checkout_paid_closes_and_releases():
    """S5a-AC-02：T1 选 1 人 + T2 全部 2 人合并结账，付清后 T1 继续、T2 释放。"""
    t = await setup_pricing()
    t1 = await register(t.ids["T001"], 3)
    t2 = await register(t.ids["T002"], 2)
    advance(60)
    picked = [t1.seats[0].id, *(s.id for s in t2.seats)]
    co = await _start(picked)
    assert co.status == "OPEN" and len(co.order.lines) == 3
    assert co.order.total_fen == HOURLY * 3
    assert (await _session(t1.id)).seats[0].status == "QUOTED"
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    async with UnitOfWork() as s:
        done = await service.get_checkout(s, co.id)
    assert done.status == "COMPLETED"
    assert {x.status for x in done.seats} == {"CLOSED"}
    s1, s2 = await _session(t1.id), await _session(t2.id)
    assert s1.status == "OPEN" and s1.active_count == 2
    assert s2.status == "RELEASED" and s2.release_reason == "ALL_CLOSED"
    await drain()  # 订阅者幂等：再处理一次不出错


async def test_cancel_keeps_start_and_requote_counts_from_original():
    """S5a-AC-03：取消结账后回到计时，开始时间不变；再结账从原开始时间算。"""
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 1)
    seat = sess.seats[0]
    advance(60)
    co = await _start([seat.id])
    async with UnitOfWork() as s:
        cancelled = await service.cancel_checkout(s, co.id, actor=CLERK)
    assert cancelled.status == "CANCELLED" and cancelled.order.status == "VOIDED"
    after = (await _session(sess.id)).seats[0]
    assert (after.status, after.started_at, after.billing_end_at) == (
        "ACTIVE",
        seat.started_at,
        None,
    )
    advance(30)
    again = await _start([seat.id])
    assert again.order.lines[0].minutes == 90


async def test_quoted_seat_is_locked_for_other_operations():
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 2)
    await _start([sess.seats[0].id])
    async with UnitOfWork() as s:
        e = await error(
            service.move_seats(
                s, MoveIn(seat_ids=[sess.seats[0].id], target_table_id=t.ids["T002"]), actor=CLERK
            )
        )
    assert e.code == "SES_SEAT_NOT_ACTIVE" and "结账中" in e.message
    assert await outcome(_start([sess.seats[0].id])) == "SES_SEAT_NOT_ACTIVE"
    alice = await customer("alice")
    r = await outcome(self_bind(t.tokens["T001"], alice, sess.seats[0].id))
    assert r == "SES_SEAT_NOT_ACTIVE"
    async with UnitOfWork() as s:
        board_seats = next(x for x in (await service.board(s)).tables if x.code == "T001").seats
    assert [b.status for b in board_seats] == ["QUOTED", "ACTIVE"]
    assert board_seats[0].checkout_id is not None


async def test_expired_quote_rejects_payment_then_renew():
    """S5a-AC-04、05：过期报价不能收款；重新报价按此刻，填了离开时间的玩家不变，且有审计。"""
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 2)
    a, b = sess.seats
    advance(90)
    left = clock.now() - timedelta(minutes=30)
    co = await _start([a.id, b.id], [EndOverride(seat_id=a.id, ended_at=left, reason="提前走了")])
    assert [x.minutes for x in co.order.lines] == [60, 90]
    advance(10)
    assert (await error(_cash(co.order.id, 100))).code == "TXN_QUOTE_EXPIRED"
    async with UnitOfWork() as s:
        renewed = await service.renew_quote(s, co.id, actor=CLERK)
    assert renewed.order.id != co.order.id and renewed.status == "OPEN"
    assert [x.minutes for x in renewed.order.lines] == [60, 100]
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, co.order.id)).status == "VOIDED"
        logs = (
            (
                await s.execute(
                    select(AuditLog).where(AuditLog.action == "ses.checkout.end_override")
                )
            )
            .scalars()
            .all()
        )
    assert len(logs) == 1 and logs[0].reason == "提前走了"
    bad = clock.now() + timedelta(minutes=1)
    async with UnitOfWork() as s:
        await service.cancel_checkout(s, co.id, actor=CLERK)
    e = await error(_start([b.id], [EndOverride(seat_id=b.id, ended_at=bad, reason="x")]))
    assert e.code == "SES_END_OUT_OF_RANGE"


async def test_partial_payment_blocks_cancel_and_waive_closes():
    """部分付款后不能取消；店长把剩余免单 → 订单 PAID → 玩家 CLOSED（S5a-AC-10 的免单部分）。"""
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 1)
    advance(60)
    co = await _start([sess.seats[0].id])
    await _cash(co.order.id, 500)
    async with UnitOfWork() as s:
        e = await error(service.cancel_checkout(s, co.id, actor=CLERK))
    assert e.code == "SES_CHECKOUT_HAS_PAYMENT"
    async with UnitOfWork() as s:
        await orders.adjust(s, co.order.id, AdjustIn(kind="WAIVE", reason="老顾客"), actor=MANAGER)
    await drain()
    assert (await _session(sess.id)).status == "RELEASED"


async def test_debt_blocks_binding_until_paid():
    """S5a-AC-08：已绑定顾客代结账转欠款；欠款期间不能被绑定；补缴后可以。"""
    t = await setup_pricing()
    alice = await customer("alice")
    sess = await register(t.ids["T001"], 1, [await identity_code(alice)])
    advance(60)
    async with UnitOfWork() as s:
        out = await service.close_with_debt(
            s, CloseSeatsIn(seat_ids=[sess.seats[0].id], reason="没结账走了"), actor=MANAGER
        )
    assert out[0].status == "RELEASED" and out[0].seats[0].status == "CLOSED_WITH_DEBT"
    async with UnitOfWork() as s:
        debts = await orders.list_debts(s, alice.user_id)
    assert len(debts) == 1 and debts[0].total_fen == HOURLY
    again = await register(t.ids["T002"], 1)
    r = await outcome(self_bind(t.tokens["T002"], alice, again.seats[0].id))
    assert r == "SES_BIND_BLOCKED"
    async with UnitOfWork() as s:
        p = await pay.initiate(s, (await orders.get_order(s, debts[0].id)).pay_code, user=alice)
    assert await _callback(p.payment_id, p.amount_fen)
    await drain()
    assert await outcome(self_bind(t.tokens["T002"], alice, again.seats[0].id)) == "ok"


async def test_write_off_unbound_only():
    """S5a-AC-09：未绑定访客登记坏账；已绑定的只能转欠款；未绑定的不能转欠款。"""
    t = await setup_pricing()
    alice = await customer("alice")
    sess = await register(t.ids["T001"], 2, [await identity_code(alice)])
    bound, guest = by_label(sess, "T1-01"), by_label(sess, "T1-02")
    advance(30)
    async with UnitOfWork() as s:
        e = await error(
            service.write_off(s, CloseSeatsIn(seat_ids=[bound], reason="x"), actor=MANAGER)
        )
    assert e.code == "SES_WRITE_OFF_NEEDS_UNBOUND"
    async with UnitOfWork() as s:
        e = await error(
            service.close_with_debt(s, CloseSeatsIn(seat_ids=[guest], reason="x"), actor=MANAGER)
        )
    assert e.code == "SES_DEBT_NEEDS_BOUND"
    async with UnitOfWork() as s:
        out = await service.write_off(
            s, CloseSeatsIn(seat_ids=[guest], reason="跑单"), actor=MANAGER
        )
    seat = next(x for x in out[0].seats if x.id == guest)
    assert seat.status == "WRITTEN_OFF" and out[0].status == "OPEN"


async def test_moved_seat_billed_by_segments():
    """换桌后分段计费，计时连续（R23）。"""
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 1)
    advance(40)
    async with UnitOfWork() as s:
        await service.move_seats(
            s, MoveIn(seat_ids=[sess.seats[0].id], target_table_id=t.ids["T002"]), actor=CLERK
        )
    advance(50)
    co = await _start([sess.seats[0].id])
    snap = co.order.lines[0].snapshot
    assert [x["actual_minutes"] for x in snap["segments"]] == [40, 50]  # type: ignore[index]
    assert co.order.total_fen == HOURLY * 90 // 60


async def test_concurrent_checkout_one_wins():
    """S5a-AC-12：两个店员同时把同一玩家选进结账单，一个成功，一个 409。"""
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 1)
    advance(60)
    results = await asyncio.gather(*[outcome(_start([sess.seats[0].id])) for _ in range(2)])
    assert sorted(results) == ["SES_SEAT_NOT_ACTIVE", "ok"]
