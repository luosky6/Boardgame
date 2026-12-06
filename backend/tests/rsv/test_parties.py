"""S7b 拼团：S7b-AC-01~08。

时钟冻结在 T0 = 上海 2026-12-05（周六）18:00；测试门店周五、周六 12:00~次日 02:00 营业。
截止提前量默认 120 分钟。
"""

import asyncio
import uuid
from datetime import timedelta

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.plt.service import notify
from app.rsv.schemas import CancelIn, PartyIn, PartyOut
from app.rsv.service import parties
from app.ses import service as ses
from app.ses.schemas import RegisterIn
from app.txn import service as txn
from tests.gam.helpers import MANAGER as GAM_MANAGER
from tests.gam.helpers import title_in
from tests.plt.helpers import client
from tests.rsv.test_reservations import at, drain, ses_tables, settings
from tests.ses.helpers import CLERK, customer, error, outcome
from tests.txn.helpers import MANAGER, item, setup_pricing


async def create(
    p: Principal, hours: float = 3, minutes: int = 180, lo: int = 2, hi: int = 4, **kw
) -> PartyOut:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await parties.create(
            s,
            PartyIn(
                start_at=clock.now() + timedelta(hours=hours),
                minutes=minutes,
                min_size=lo,
                max_size=hi,
                **kw,
            ),
            actor=p,
        )


async def join(pid: uuid.UUID, p: Principal) -> PartyOut:
    async with UnitOfWork() as s:
        return await parties.join(s, pid, actor=p)


async def leave(pid: uuid.UUID, p: Principal) -> PartyOut:
    async with UnitOfWork() as s:
        return await parties.leave(s, pid, actor=p)


async def cancel(pid: uuid.UUID, p: Principal, reason: str | None = None) -> PartyOut:
    async with UnitOfWork() as s:
        return await parties.cancel(s, pid, CancelIn(reason=reason), actor=p)


async def get(pid: uuid.UUID, viewer: Principal | None = None) -> PartyOut:
    async with UnitOfWork() as s:
        return await parties.detail(s, pid, viewer=viewer.user_id if viewer else None)


async def sweep() -> int:
    async with UnitOfWork() as s:
        return await parties.sweep(s)


def sent(template: str) -> list[notify.Sent]:
    return [x for x in notify.mock_sent() if x.template == template]


# ---------- S7b-AC-01 ----------


async def test_create_validation_and_limits():
    await setup_pricing()
    alice = await customer("alice")
    async with UnitOfWork() as s:
        title = await gam.create_title(s, title_in("卡坦"), actor=GAM_MANAGER)
    p = await create(alice, title_id=title.id, beginner_friendly=True, intro="新手教学")
    assert p.status == "OPEN" and p.member_count == 1 and p.organizer and p.joined
    assert p.title is not None and p.title.name == "卡坦"
    assert p.deadline_at == p.start_at - timedelta(minutes=120)
    assert p.members is not None and p.members[0].organizer and p.members[0].me

    # 离开始不到截止提前量
    assert (await error(create(alice, hours=1.5))).code == "RSV_PARTY_TOO_LATE"
    assert (await error(create(alice, hours=24 * 15))).code == "RSV_TOO_FAR_AHEAD"
    assert (await error(create(alice, hours=48))).code == "RSV_OUTSIDE_HOURS"
    assert (await error(create(alice, hi=13))).code == "RSV_PARTY_SIZE_INVALID"
    assert (await error(create(alice, title_id=uuid.uuid4()))).code == "RSV_WISH_INVALID"
    await create(alice, hours=4)
    assert (await error(create(alice, hours=5))).code == "RSV_TOO_MANY"

    # 有欠款不能发起（AC-27）
    bob = await customer("bob")
    tables = list((await ses_tables()).values())
    async with UnitOfWork() as s:
        await txn.create_debt_orders(s, items=[item(tables[0], 60, bob.user_id)], actor=MANAGER)
    assert (await error(create(bob))).code == "RSV_DEBT_OUTSTANDING"


# ---------- S7b-AC-02、03 ----------


async def test_join_confirms_and_notifies():
    await setup_pricing()
    alice, bob, carol = await customer("alice"), await customer("bob"), await customer("carol")
    p = await create(alice, lo=3, hi=3)
    p = await join(p.id, bob)
    assert p.status == "OPEN" and p.member_count == 2 and p.joined and not p.organizer
    assert (await error(join(p.id, bob))).code == "RSV_PARTY_ALREADY_JOINED"
    before = len(sent("PARTY_CONFIRMED"))
    p = await join(p.id, carol)
    assert p.status == "CONFIRMED" and p.full
    await drain()
    got = sent("PARTY_CONFIRMED")[before:]
    assert len(got) == 1
    assert set(got[0].user_ids) == {alice.user_id, bob.user_id, carol.user_id}
    dave = await customer("dave")
    assert (await error(join(p.id, dave))).code == "RSV_PARTY_FULL"


async def test_concurrent_join_last_spot():
    await setup_pricing()
    alice = await customer("alice")
    p = await create(alice, lo=2, hi=3)
    others = [await customer(f"u{i}") for i in range(4)]
    results = await asyncio.gather(*(outcome(join(p.id, u)) for u in others))
    assert results.count("ok") == 2
    assert set(results) <= {"ok", "RSV_PARTY_FULL"}
    got = await get(p.id)
    assert got.member_count == 3 and got.members is not None and len(got.members) == 3


# ---------- S7b-AC-04 ----------


async def test_leave_rules():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    p = await create(alice, lo=2, hi=4)
    p = await join(p.id, bob)
    assert p.status == "CONFIRMED"
    p = await leave(p.id, bob)
    assert p.status == "OPEN" and p.member_count == 1 and not p.joined
    assert (await error(leave(p.id, bob))).code == "RSV_PARTY_NOT_MEMBER"
    assert (await error(leave(p.id, alice))).code == "RSV_PARTY_ORGANIZER"
    # 退出后可以再加入
    p = await join(p.id, bob)
    assert p.status == "CONFIRMED"
    # 截止后不能加入、退出
    at(3 * 60 - 119)  # 开始前 119 分钟
    carol = await customer("carol")
    assert (await error(join(p.id, carol))).code == "RSV_PARTY_CLOSED"
    assert (await error(leave(p.id, bob))).code == "RSV_PARTY_CLOSED"


# ---------- S7b-AC-05 ----------


async def test_deadline_cancels_and_completes():
    await setup_pricing()
    alice, bob, carol = await customer("alice"), await customer("bob"), await customer("carol")
    short = await create(alice, lo=3, hi=4)
    await join(short.id, bob)
    done = await create(carol, lo=2, hi=4)
    await join(done.id, bob)
    at(61)  # 两个拼团都过了截止
    assert await sweep() == 1
    got = await get(short.id)
    assert got.status == "CANCELLED" and got.cancelled_by == "SYSTEM"
    assert (await get(done.id)).status == "CONFIRMED"
    await drain()
    last = sent("PARTY_CANCELLED")[-1]
    assert set(last.user_ids) == {alice.user_id, bob.user_id}
    # 成团但没有到店：结束后 COMPLETED（未到店）
    at(3 * 60 + 181)
    assert await sweep() == 1
    async with UnitOfWork() as s:
        row = await parties._load(s, done.id)
        assert row.status == "COMPLETED" and row.arrived_table_session_id is None


# ---------- S7b-AC-06 ----------


async def test_lobby_filters_and_privacy():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    async with UnitOfWork() as s:
        title = await gam.create_title(s, title_in("卡坦"), actor=GAM_MANAGER)
    a = await create(alice, title_id=title.id, beginner_friendly=True, lo=2, hi=2)
    b = await create(bob, hours=4)
    await join(a.id, bob)  # a 已满
    async with client(alice) as c:
        rows = (await c.get("/api/v1/rsv/parties")).json()
        assert [x["id"] for x in rows] == [str(a.id), str(b.id)]
        assert rows[0]["members"] is None and "user_id" not in str(rows[0])
        rows = (await c.get("/api/v1/rsv/parties", params={"has_spots": True})).json()
        assert [x["id"] for x in rows] == [str(b.id)]
        rows = (await c.get("/api/v1/rsv/parties", params={"beginner_friendly": True})).json()
        assert [x["id"] for x in rows] == [str(a.id)]
        rows = (await c.get("/api/v1/rsv/parties", params={"title_id": str(title.id)})).json()
        assert [x["id"] for x in rows] == [str(a.id)]
        rows = (await c.get("/api/v1/rsv/parties", params={"day": "2026-12-06"})).json()
        assert rows == []
        detail = (await c.get(f"/api/v1/rsv/parties/{a.id}")).json()
        assert len(detail["members"]) == 2 and all(m["nickname"] for m in detail["members"])
        assert set(detail["members"][0]) == {"nickname", "organizer", "me"}
        mine = (await c.get("/api/v1/rsv/me/parties")).json()
        assert [x["id"] for x in mine] == [str(a.id)]
    async with client(bob) as c:
        mine = (await c.get("/api/v1/rsv/me/parties")).json()
        assert {x["id"] for x in mine} == {str(a.id), str(b.id)}


# ---------- S7b-AC-07 ----------


async def register(table_id: uuid.UUID, pid: uuid.UUID):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await ses.register_players(
            s, table_id, RegisterIn(count=2, party_id=pid), actor=CLERK
        )


async def test_arrival_links_party():
    await setup_pricing()
    t = await ses_tables()
    alice, bob = await customer("alice"), await customer("bob")
    p = await create(alice, lo=2)
    open_one = await create(bob, lo=3)
    assert (await error(register(t["T001"], open_one.id))).code == "RSV_NOT_ARRIVABLE"
    await join(p.id, bob)
    async with client(CLERK) as c:
        arr = (await c.get("/api/v1/rsv/arrivals")).json()
        assert [x["id"] for x in arr["parties"]] == [str(p.id)]
    out = await register(t["T001"], p.id)
    async with UnitOfWork() as s:
        row = await parties._load(s, p.id)
        assert row.status == "COMPLETED" and row.arrived_table_session_id == out.id
    assert (await error(register(t["T002"], p.id))).code == "RSV_NOT_ARRIVABLE"
    await cancel(open_one.id, bob)
    assert (await error(register(t["T002"], open_one.id))).code == "RSV_NOT_ARRIVABLE"
    # 一次登记只能关联一个
    async with client(CLERK) as c:
        r = await c.post(
            f"/api/v1/ses/tables/{t['T002']}/players",
            json={"count": 1, "reservation_id": str(uuid.uuid4()), "party_id": str(p.id)},
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 422


# ---------- S7b-AC-08 ----------


async def test_cancel_permissions_and_debt_join():
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    p = await create(alice)
    await join(p.id, bob)
    assert (await error(cancel(p.id, bob))).code == "RSV_NOT_OWNER"
    assert (await error(cancel(p.id, CLERK))).code == "RSV_REASON_REQUIRED"
    before = len(sent("PARTY_CANCELLED"))
    got = await cancel(p.id, alice)
    assert got.status == "CANCELLED" and got.cancelled_by == "USER"
    await drain()
    last = sent("PARTY_CANCELLED")[before:]
    assert len(last) == 1 and last[0].user_ids == (bob.user_id,)
    assert (await error(cancel(p.id, alice))).code == "RSV_NOT_CANCELLABLE"

    q = await create(alice, hours=4)
    got = await cancel(q.id, CLERK, reason="店内活动")
    assert got.cancelled_by == "STAFF"
    async with client(CLERK) as c:
        rows = (await c.get("/api/v1/rsv/staff/parties")).json()
        assert {x["id"] for x in rows} == {str(p.id), str(q.id)}

    carol = await customer("carol")
    tables = list((await ses_tables()).values())
    async with UnitOfWork() as s:
        await txn.create_debt_orders(s, items=[item(tables[0], 60, carol.user_id)], actor=MANAGER)
    r = await create(bob, hours=5)
    assert (await error(join(r.id, carol))).code == "RSV_DEBT_OUTSTANDING"


async def test_settings_fields():
    await setup_pricing()
    await settings(party_max_size=6, party_deadline_minutes=30)
    alice = await customer("alice")
    assert (await error(create(alice, hi=7))).code == "RSV_PARTY_SIZE_INVALID"
    p = await create(alice, hours=1, hi=6)
    assert p.deadline_at == p.start_at - timedelta(minutes=30)
