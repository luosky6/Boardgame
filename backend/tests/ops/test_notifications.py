"""S8a 通知中心与实时信号：S8a-AC-08、09。"""

import asyncio

from app.core.db import UnitOfWork
from app.ops import hooks as _ops_hooks  # noqa: F401
from app.ops.schemas import CustomerTicketIn, StaffTicketIn
from app.ops.service import exceptions, tickets
from app.plt import hooks as _plt_hooks  # noqa: F401 — 通知中心、实时信号
from app.plt.adapters import group_bot
from app.plt.api import signal_stream
from app.plt.models import Notification
from app.plt.service import realtime
from tests.iam.helpers import make_staff
from tests.ops.test_tickets import drain, seated
from tests.plt.helpers import client
from tests.ses.helpers import advance, customer, make_tables, register


async def unread(p) -> int:  # type: ignore[no-untyped-def]
    async with client(p) as c:
        r = await c.get("/api/v1/plt/notifications/unread-count")
        assert r.status_code == 200
        return r.json()["count"]


async def test_ticket_and_exception_notify_staff():
    t = await make_tables()
    _, x = await make_staff("x")
    _, y = await make_staff("y")
    _, boss = await make_staff("boss", "manager")
    bot_before = len(group_bot.mock_sent())
    alice = await seated("alice", t.ids["T001"])
    async with UnitOfWork() as s:
        await tickets.customer_call(s, CustomerTicketIn(type="CALL"), actor=alice)
    await drain()
    assert await unread(x) == 1 and await unread(y) == 1
    async with client(x) as c:
        rows = (await c.get("/api/v1/plt/notifications")).json()
        assert rows[0]["title"] == "T001 呼叫店员" and rows[0]["read"] is False
        assert set(rows[0]["payload"]) == {"ticket_id", "type", "table_code"}
        assert (await c.post("/api/v1/plt/notifications/read")).status_code == 204
    assert await unread(x) == 0 and await unread(y) == 1
    sent = group_bot.mock_sent()[bot_before:]
    assert [m.template for m in sent] == ["TICKET_CREATED"]
    assert "alice" not in sent[0].text

    # 清理类工单不发群机器人；指派只通知被指派的人
    advance(1)
    async with UnitOfWork() as s:
        tk = await tickets.staff_create(s, StaffTicketIn(type="CLEAN"), actor=x)
        await tickets.assign(s, tk.id, y.staff_id, actor=boss)  # type: ignore[arg-type]
    await drain()
    assert len(group_bot.mock_sent()) == bot_before + 1
    assert await unread(x) == 1  # 新清理工单
    assert await unread(y) == 3  # 呼叫 + 清理 + 指派给我
    async with client(y) as c:
        titles = [r["title"] for r in (await c.get("/api/v1/plt/notifications")).json()]
    assert titles[0] == "指派给你：清理"

    # 新异常：站内 + 群机器人
    async with UnitOfWork() as s:
        await register(t.ids["T002"], 1)
    advance(8 * 60 + 1)
    async with UnitOfWork() as s:
        await exceptions.check_overtime(s)
    await drain()
    assert group_bot.mock_sent()[-1].template == "EXCEPTION_RAISED"
    async with UnitOfWork() as s:
        from sqlalchemy import select

        rows = (await s.scalars(select(Notification).order_by(Notification.created_at))).all()
    assert {r.channel for r in rows} == {"IN_APP", "GROUP_BOT"}
    for r in rows:
        assert "user_id" not in r.payload


async def test_customer_cannot_use_staff_channels():
    alice = await customer("alice")
    async with client(alice) as c:
        assert (await c.get("/api/v1/plt/notifications")).status_code == 403
        assert (await c.get("/api/v1/plt/stream")).status_code == 403


async def test_stream_gets_change_signals():
    t = await make_tables()
    _, x = await make_staff("x")
    gen = signal_stream(None, heartbeat=0.05)
    assert await gen.__anext__() == "retry: 3000\n\n"
    first = asyncio.ensure_future(gen.__anext__())
    await asyncio.sleep(0.01)
    assert realtime.listeners() == 1
    async with UnitOfWork() as s:
        await tickets.staff_create(s, StaffTicketIn(type="OTHER", table_id=t.ids["T001"]), actor=x)
    await drain()
    seen = [await first]
    for _ in range(4):
        seen.append(await gen.__anext__())
    joined = "".join(seen)
    assert "data: tickets" in joined and "data: notifications" in joined
    await gen.aclose()
    assert realtime.listeners() == 0
