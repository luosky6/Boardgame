"""S12a 等位：S12a-AC-01~10。

时钟冻结在 T0 = 上海 2026-12-05（周六）18:00；测试门店周五、周六 12:00~次日 02:00 营业。
叫号时限默认 10 分钟。
"""

import asyncio
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.plt.models import Notification
from app.plt.service import events, notify
from app.rsv.models import WaitlistTicket
from app.rsv.schemas import CancelIn, StaffWaitlistIn, WaitlistIn, WaitlistOut
from app.rsv.service import waitlist
from app.rsv.service.reservations import SYSTEM
from app.txn import service as txn
from tests.plt.helpers import client
from tests.rsv.test_reservations import at, drain, ses_tables, settings
from tests.ses.helpers import CLERK, customer, error
from tests.txn.helpers import MANAGER, item, setup_pricing


async def take(p: Principal, size: int = 2) -> WaitlistOut:
    async with UnitOfWork() as s:
        return await waitlist.take(s, WaitlistIn(party_size=size), actor=p)


async def staff_take(size: int = 2, note: str | None = None) -> WaitlistOut:
    async with UnitOfWork() as s:
        return await waitlist.staff_take(
            s, StaffWaitlistIn(party_size=size, note=note), actor=CLERK
        )


async def act(name: str, tid: uuid.UUID) -> WaitlistOut:
    async with UnitOfWork() as s:
        return await getattr(waitlist, name)(s, tid, actor=CLERK)  # type: ignore[no-any-return]


async def cancel(tid: uuid.UUID, p: Principal, reason: str | None = None) -> WaitlistOut:
    async with UnitOfWork() as s:
        return await waitlist.cancel(s, tid, CancelIn(reason=reason), actor=p)


async def mine(p: Principal) -> WaitlistOut | None:
    async with UnitOfWork() as s:
        assert p.user_id is not None
        return await waitlist.mine(s, p.user_id)


async def sweep() -> int:
    async with UnitOfWork() as s:
        return await waitlist.sweep(s)


def sent(template: str) -> list[notify.Sent]:
    return [x for x in notify.mock_sent() if x.template == template]


# ---------- S12a-AC-01 ----------


async def test_take_and_limits():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    a = await take(alice, 3)
    assert a.number == 1 and a.status == "WAITING" and a.ahead == 0 and not a.by_staff
    b = await take(bob)
    assert b.number == 2 and b.ahead == 1
    assert (await error(take(alice))).code == "RSV_WAITLIST_ALREADY"
    assert (await error(take(await customer("carol"), 21))).code == "RSV_PARTY_SIZE_INVALID"

    # 有欠款（AC-27）
    dave = await customer("dave")
    tables = list((await ses_tables()).values())
    async with UnitOfWork() as s:
        await txn.create_debt_orders(s, items=[item(tables[0], 60, dave.user_id)], actor=MANAGER)
    assert (await error(take(dave))).code == "RSV_DEBT_OUTSTANDING"

    # 关闭线上取号：顾客不行，店员代取可以
    await settings(waitlist_enabled=False)
    erin = await customer("erin")
    assert (await error(take(erin))).code == "RSV_WAITLIST_CLOSED"
    assert (await staff_take()).number == 3
    await settings()

    # 不在营业时间（周日不营业）
    at(24 * 60)
    assert (await error(take(erin))).code == "RSV_WAITLIST_CLOSED"


# ---------- S12a-AC-02 ----------


async def test_concurrent_numbers_unique():
    await setup_pricing()
    people = [await customer(f"u{i}") for i in range(6)]
    got = await asyncio.gather(*(take(p) for p in people))
    assert sorted(t.number for t in got) == [1, 2, 3, 4, 5, 6]


# ---------- S12a-AC-03 ----------


async def test_ahead_counts_only_active_smaller_numbers():
    await setup_pricing()
    a, b, c, d = [await customer(n) for n in ("a", "b", "c", "d")]
    ta, tb, tc = await take(a), await take(b), await take(c)
    td = await take(d)
    assert td.ahead == 3
    await cancel(ta.id, a)
    await act("seat", tb.id)
    me = await mine(d)
    assert me is not None and me.ahead == 1
    await act("call", tc.id)
    assert (await mine(d)).ahead == 1  # type: ignore[union-attr]  # 已叫号还算在前面
    await act("skip", tc.id)
    assert (await mine(d)).ahead == 0  # type: ignore[union-attr]
    assert await mine(a) is None


# ---------- S12a-AC-04 ----------


async def test_call_notifies_and_times_out():
    await setup_pricing()
    alice = await customer("alice")
    t = await take(alice)
    before_called, before_ended = len(sent("WAITLIST_CALLED")), len(sent("WAITLIST_ENDED"))
    t = await act("call", t.id)
    assert t.status == "CALLED" and t.call_deadline_at == clock.now() + timedelta(minutes=10)
    await drain()
    got = sent("WAITLIST_CALLED")[before_called:]
    assert len(got) == 1 and got[0].user_ids == (alice.user_id,)

    # 再次叫号：截止时间重新计算
    at(5)
    t = await act("call", t.id)
    assert t.call_deadline_at == clock.now() + timedelta(minutes=10)
    at(14)
    assert await sweep() == 0
    at(15)
    assert await sweep() == 1
    me = await mine(alice)
    assert me is None
    async with UnitOfWork() as s:
        row = await s.get(WaitlistTicket, t.id)
        assert row is not None and row.status == "EXPIRED" and row.end_reason == "TIMEOUT"
    await drain()
    ended = sent("WAITLIST_ENDED")[before_ended:]
    assert len(ended) == 1 and ended[0].data["result"] == "叫号超时已过号"


# ---------- S12a-AC-05 ----------


async def test_state_rules():
    await setup_pricing()
    alice = await customer("alice")
    t = await take(alice)
    assert (await error(act("skip", t.id))).code == "RSV_WAITLIST_STATE"  # 没叫号不能过号
    await act("seat", t.id)
    for name in ("call", "seat", "skip"):
        assert (await error(act(name, t.id))).code == "RSV_WAITLIST_STATE"
    assert (await error(cancel(t.id, alice))).code == "RSV_WAITLIST_STATE"
    # 入座后可以重新取号
    assert (await take(alice)).number == 2


# ---------- S12a-AC-06 ----------


async def test_permissions():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    t = await take(alice)
    assert (await error(cancel(t.id, bob))).code == "RSV_NOT_OWNER"
    assert (await error(cancel(t.id, CLERK))).code == "RSV_REASON_REQUIRED"
    async with client(alice) as c:
        r = await c.post(f"/api/v1/rsv/waitlist/{t.id}/call", headers={"Idempotency-Key": "k1"})
        assert r.status_code == 403
        assert (await c.get("/api/v1/rsv/staff/waitlist")).status_code == 403
    before = len(sent("WAITLIST_ENDED"))
    out = await cancel(t.id, CLERK, "顾客电话说不来了")
    assert out.status == "CANCELLED" and out.end_reason == "STAFF"
    await drain()
    assert len(sent("WAITLIST_ENDED")) == before + 1


# ---------- S12a-AC-07 ----------


async def test_day_end_and_numbers_reset():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    ta = await take(alice)
    await act("call", (await take(bob)).id)
    # 下一个营业的日子：周五 18:00
    at(6 * 24 * 60)
    assert await sweep() == 2
    async with UnitOfWork() as s:
        row = await s.get(WaitlistTicket, ta.id)
        assert row is not None and row.status == "EXPIRED" and row.end_reason == "DAY_END"
    assert (await take(alice)).number == 1


# ---------- S12a-AC-08 ----------


async def _release() -> None:
    async with UnitOfWork() as s:
        await events.publish(
            s,
            "TABLE_RELEASED",
            {"table_session_id": str(uuid.uuid4()), "table_id": str(uuid.uuid4()), "reason": "X"},
            actor=SYSTEM,
        )
    await drain()


async def _free_notices() -> list[Notification]:
    async with UnitOfWork() as s:
        rows = await s.scalars(
            select(Notification).where(Notification.template == "WAITLIST_TABLE_FREE")
        )
        return list(rows)


async def test_table_released_notifies_staff_when_waiting():
    await setup_pricing()
    await _release()
    assert await _free_notices() == []
    await take(await customer("alice"))
    await staff_take()
    await _release()
    rows = await _free_notices()
    assert len(rows) == 1 and rows[0].title == "有空桌：等位 2 组"
    assert rows[0].payload == {"waiting": 2}


# ---------- S12a-AC-09 ----------


async def test_staff_take_and_summary():
    await setup_pricing()
    t = await staff_take(4, "窗边")
    assert t.by_staff and t.user_code is None and t.note == "窗边"
    alice = await customer("alice")
    await take(alice)
    async with client(None) as c:
        assert (await c.get("/api/v1/rsv/waitlist/summary")).json() == {
            "enabled": True,
            "waiting": 2,
        }
    async with client(CLERK) as c:
        rows = (await c.get("/api/v1/rsv/staff/waitlist")).json()
        assert [x["number"] for x in rows] == [1, 2]
        assert rows[1]["user_code"] and "user_id" not in rows[1]
        r = await c.post(
            "/api/v1/rsv/staff/waitlist",
            json={"party_size": 2, "note": "门口"},
            headers={"Idempotency-Key": "s1"},
        )
        assert r.status_code == 201 and r.json()["number"] == 3
    async with client(alice) as c:
        me = (await c.get("/api/v1/rsv/me/waitlist")).json()
        assert me["number"] == 2 and me["ahead"] == 1 and me["user_code"] is None


# ---------- S12a-AC-10 ----------


async def test_user_deleted_cancels_ticket():
    await setup_pricing()
    alice = await customer("alice")
    t = await take(alice)
    before = len(sent("WAITLIST_ENDED"))
    async with UnitOfWork() as s:
        await events.publish(s, "USER_DELETED", {"user_id": str(alice.user_id)}, actor=SYSTEM)
    await drain()
    async with UnitOfWork() as s:
        row = await s.get(WaitlistTicket, t.id)
        assert row is not None and row.status == "CANCELLED" and row.end_reason == "USER_DELETED"
    assert len(sent("WAITLIST_ENDED")) == before  # 注销不通知
