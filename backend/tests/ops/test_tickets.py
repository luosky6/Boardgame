"""S8a 工单：S8a-AC-01~05。时钟冻结在 T0 = 上海 2026-12-05（周六）18:00。"""

import asyncio
import uuid
from typing import Any

from app.core import clock
from app.core.auth import Principal
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 TABLE_RELEASED
from app.gam import service as gam
from app.gam.schemas import PlaceIn, ReshelveIn
from app.ops import hooks as _ops_hooks  # noqa: F401 — 归位工单
from app.ops.models import ServiceTicket
from app.ops.schemas import CustomerTicketIn, OpsSettings, StaffTicketIn
from app.ops.service import settings as ops_settings
from app.ops.service import tickets
from app.plt.dispatcher import Dispatcher
from app.ses import service as ses
from app.ses.schemas import RemoveIn
from tests.gam.helpers import make_copy, make_world
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import (
    CLERK,
    customer,
    error,
    identity_code,
    make_tables,
    outcome,
    register,
)
from tests.ses.helpers import advance as later
from tests.txn.helpers import MANAGER


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def call(p: Principal, type_: str = "TEACH"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await tickets.customer_call(s, CustomerTicketIn(type=type_), actor=p)  # type: ignore[arg-type]


async def new(type_: str, table_id: uuid.UUID | None = None, actor: Principal = CLERK):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await tickets.staff_create(
            s,
            StaffTicketIn(type=type_, table_id=table_id),  # type: ignore[arg-type]
            actor=actor,
        )


async def act(name: str, tid: uuid.UUID, actor: Principal = CLERK):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await getattr(tickets, name)(s, tid, actor=actor)


async def listed(view: str, actor: Principal = CLERK):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await tickets.list_tickets(s, view, viewer=actor)


async def seated(name: str, table_id: uuid.UUID) -> Principal:
    p = await customer(name)
    await register(table_id, 1, [await identity_code(p)])
    return p


# ---------- S8a-AC-01 ----------


async def test_customer_call_dedup_and_seated_only():
    t = await make_tables()
    alice = await seated("alice", t.ids["T001"])
    bob = await customer("bob")
    first = await call(alice)
    assert (
        not first.existing and first.ticket.status == "OPEN" and first.ticket.table_code == "T001"
    )
    # 同桌另一位顾客再叫教学 → 已有
    carol = await customer("carol")
    await register(t.ids["T001"], 1, [await identity_code(carol)])
    again = await call(carol)
    assert again.existing and again.ticket.id == first.ticket.id
    # 不同类型是另一条
    assert not (await call(carol, "CALL")).existing
    # 不在桌
    assert (await error(call(bob))).code == "OPS_NOT_SEATED"
    # 顾客撤回自己的；别人的不行
    async with UnitOfWork() as s:
        e = await error(tickets.customer_cancel(s, first.ticket.id, actor=carol))
    assert e.code == "OPS_NOT_OWNER"
    async with UnitOfWork() as s:
        out = await tickets.customer_cancel(s, first.ticket.id, actor=alice)
    assert out.status == "CANCELLED"
    assert not (await call(carol)).existing  # 撤回后可以再叫
    async with client(alice) as c:
        mine = (await c.get("/api/v1/ops/me/tickets")).json()
        assert mine == []
    async with client(carol) as c:
        mine = (await c.get("/api/v1/ops/me/tickets")).json()
        assert {m["type"] for m in mine} == {"CALL", "TEACH"}
        assert "assignee_staff_id" not in mine[0]


async def test_concurrent_customer_calls():
    t = await make_tables()
    a = await seated("a", t.ids["T001"])
    b = await customer("b")
    await register(t.ids["T001"], 1, [await identity_code(b)])
    results = await asyncio.gather(call(a, "CLEAN"), call(b, "CLEAN"))
    assert sorted(r.existing for r in results) == [False, True]
    assert results[0].ticket.id == results[1].ticket.id


# ---------- S8a-AC-02 ----------


async def test_open_list_priority_order():
    t = await make_tables()
    teach = await new("TEACH", t.ids["T001"])
    later(1)
    clean = await new("CLEAN", t.ids["T002"])
    later(1)
    call1 = await new("CALL", t.ids["T002"])
    later(1)
    call2 = await new("CALL", t.ids["T001"])
    ids = [x.id for x in await listed("open")]
    assert ids == [call1.id, call2.id, teach.id, clean.id]
    # 改优先级：清理排到最前
    async with UnitOfWork() as s:
        cur = await ops_settings.get_settings(s)
        pr = dict(cur.ticket_priority)
        pr["CLEAN"] = 1
        await ops_settings.put_settings(
            s, OpsSettings(ticket_priority=pr, overtime_hours=0), actor=MANAGER
        )
    ids = [x.id for x in await listed("open")]
    assert ids == [clean.id, call1.id, call2.id, teach.id]
    assert {x.id for x in await listed("all")} == {teach.id, clean.id, call1.id, call2.id}


# ---------- S8a-AC-03、04 ----------


async def test_claim_release_complete_and_assign():
    t = await make_tables()
    _, x = await make_staff("x")
    _, y = await make_staff("y")
    _, boss = await make_staff("boss", "manager")
    tk = await new("TEACH", t.ids["T001"], actor=x)
    results = await asyncio.gather(outcome(act("claim", tk.id, x)), outcome(act("claim", tk.id, y)))
    assert sorted(results) == ["OPS_TICKET_TAKEN", "ok"]
    winner, loser = (x, y) if results[0] == "ok" else (y, x)
    assert [m.id for m in await listed("mine", winner)] == [tk.id]
    assert (await error(act("complete", tk.id, loser))).code == "OPS_NOT_ASSIGNEE"
    released = await act("release", tk.id, winner)
    assert released.status == "OPEN" and released.assignee_staff_id is None
    got = await act("claim", tk.id, loser)
    assert got.status == "IN_PROGRESS" and got.mine and got.assignee_name
    done = await act("complete", tk.id, loser)
    assert done.status == "DONE" and done.done_at is not None

    # 指派：店长可以；店员不行
    tk2 = await new("CLEAN", t.ids["T002"])
    async with UnitOfWork() as s:
        out = await tickets.assign(s, tk2.id, y.staff_id, actor=boss)  # type: ignore[arg-type]
    assert out.status == "IN_PROGRESS" and out.assignee_staff_id == y.staff_id
    async with client(x) as c:
        r = await c.post(
            f"/api/v1/ops/tickets/{tk2.id}/assign",
            json={"staff_id": str(x.staff_id)},
            headers={"Idempotency-Key": "a1"},
        )
        assert r.status_code == 403
    # 店长可以代完成
    assert (await act("complete", tk2.id, boss)).status == "DONE"
    # 取消要原因（HTTP 422）；取消后不能再领
    tk3 = await new("OTHER")
    async with client(x) as c:
        r = await c.post(
            f"/api/v1/ops/tickets/{tk3.id}/cancel", json={}, headers={"Idempotency-Key": "c1"}
        )
        assert r.status_code == 422
    async with UnitOfWork() as s:
        out = await tickets.cancel(s, tk3.id, "重复", actor=x)
    assert out.status == "CANCELLED" and out.cancel_reason == "重复"
    assert (await error(act("claim", tk3.id, x))).code == "OPS_TICKET_TAKEN"


# ---------- S8a-AC-05 ----------


async def test_reshelve_tickets_follow_copies():
    t = await make_tables()
    w = await make_world()
    _, _, a = await make_copy(w, "卡坦")
    _, _, b = await make_copy(w, "阿瓦隆")
    s1 = await register(t.ids["T001"])
    async with UnitOfWork() as s:
        await gam.place(s, a.id, PlaceIn(table_id=t.ids["T001"]), actor=CLERK)
        await gam.place(s, b.id, PlaceIn(table_id=t.ids["T001"]), actor=CLERK)
    async with UnitOfWork() as s:
        await ses.remove_seats(
            s, RemoveIn(seat_ids=[x.id for x in s1.seats], reason="测试"), actor=CLERK
        )
    await drain()
    await drain()
    opened = await listed("open")
    assert sorted(x.copy_label or "" for x in opened) == sorted(
        [f"{a.code} · 卡坦", f"{b.code} · 阿瓦隆"]
    )
    assert all(x.type == "RESHELVE" and x.source == "EVENT" for x in opened)
    assert opened[0].table_code == "T001"
    # 归位工单不能手工完成
    tid_a = next(x.id for x in opened if x.copy_id == a.id)
    await act("claim", tid_a)
    assert (await error(act("complete", tid_a))).code == "OPS_RESHELVE_AUTO"
    # a 归位 → 自动完成；b 被 T002 拿走 → 自动取消
    async with UnitOfWork() as s:
        await gam.reshelve(s, ReshelveIn(copy_ids=[a.id]), actor=CLERK)
    await register(t.ids["T002"])
    async with UnitOfWork() as s:
        await gam.place(s, b.id, PlaceIn(table_id=t.ids["T002"]), actor=CLERK)
    await drain()
    await drain()
    assert await listed("open") == []
    done = {x.copy_id: x.status for x in await listed("all")}
    assert done == {a.id: "DONE", b.id: "CANCELLED"}


async def test_customer_teach_note():
    """S31：请店员教学时带上桌游和学到哪一步，店员能看到；其他呼叫不能带。"""
    t = await make_tables()
    alice = await seated("alice", t.ids["T001"])
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ops/me/tickets",
            json={"type": "TEACH", "note": "并购 · 布置"},
            headers={"Idempotency-Key": "teach"},
        )
        assert r.status_code == 200, r.text
        tid = r.json()["ticket"]["id"]
        r = await c.post(
            "/api/v1/ops/me/tickets",
            json={"type": "CALL", "note": "并购"},
            headers={"Idempotency-Key": "call"},
        )
        assert r.status_code == 422
    async with UnitOfWork() as s:
        row = await s.get(ServiceTicket, uuid.UUID(tid))
        assert row is not None and row.note == "并购 · 布置"
    # 没处理完时又学到别的地方：还是同一条，备注换成新的；手机号不留
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ops/me/tickets",
            json={"type": "TEACH", "note": "并购 · 分红 13800138000"},
            headers={"Idempotency-Key": "teach-2"},
        )
        assert r.json()["existing"] and r.json()["ticket"]["id"] == tid
    async with UnitOfWork() as s:
        again = await s.get(ServiceTicket, uuid.UUID(tid))
        assert again is not None and again.note == "并购 · 分红 138****8000"
        assert again.version == row.version + 1


async def test_call_again_while_staff_completes():
    """复审 S31-3：再次呼叫时原工单正好被完成，要新建一条，不能说"已在处理"。"""
    t = await make_tables()
    alice = await seated("alice", t.ids["T001"])

    async def call(key: str) -> Any:
        async with client(alice) as c:
            return await c.post(
                "/api/v1/ops/me/tickets",
                json={"type": "TEACH", "note": f"并购 · {key}"},
                headers={"Idempotency-Key": key},
            )

    first = (await call("one")).json()["ticket"]["id"]
    async with UnitOfWork() as s:
        row = await s.get(ServiceTicket, uuid.UUID(first), with_for_update=True)
        waiting = asyncio.create_task(call("two"))
        await asyncio.sleep(0.5)
        assert row is not None and not waiting.done()
        row.status = "DONE"
        row.done_at = clock.now()
    r = await waiting
    assert r.status_code == 200, r.text
    assert not r.json()["existing"] and r.json()["ticket"]["id"] != first
