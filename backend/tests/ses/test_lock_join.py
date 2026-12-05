"""S4-AC-01~07：锁桌（座位模型）、选座入桌、代入桌、付款人、容量、一人一桌。"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.ses import service
from app.ses.models import Seat, SeatEvent, TableSession
from app.ses.schemas import JoinIn, JoinOnBehalfIn, LockIn, SessionOut
from app.str import service as str_service
from app.str.schemas import TableServiceIn
from tests.ses.helpers import (
    CLERK,
    T0,
    advance,
    customer,
    event_types,
    identity_code,
    make_tables,
)
from tests.str.helpers import ACTOR


async def _lock(table_id, seated=2, **kw) -> SessionOut:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.lock_table(
            s, LockIn(table_id=table_id, seated_count=seated, **kw), actor=CLERK
        )


async def _join(token, p, seat_id):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.join(s, JoinIn(table_token=token, seat_id=seat_id), principal=p)


async def _on_behalf(session_id, p, seat_id):  # type: ignore[no-untyped-def]
    code = await identity_code(p)
    async with UnitOfWork() as s:
        return await service.join_on_behalf(
            s, session_id, JoinOnBehalfIn(seat_id=seat_id, identity_code=code), actor=CLERK
        )


async def _error(coro) -> AppError:  # type: ignore[no-untyped-def]
    with pytest.raises(AppError) as exc:
        await coro
    return exc.value


async def _seats(session_id) -> list[Seat]:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        rows = await s.execute(
            select(Seat).where(Seat.table_session_id == session_id).order_by(Seat.seq_no)
        )
        return list(rows.scalars())


def _no(out: SessionOut, n: int) -> uuid.UUID:
    """n 号座位的 ID。"""
    return next(s.id for s in out.seats if s.seq_no == n)


async def test_ac01_concurrent_lock_only_one_wins():
    t = await make_tables()

    async def attempt() -> str:
        try:
            await _lock(t.ids["T001"])
            return "ok"
        except AppError as e:
            return e.code

    results = await asyncio.gather(attempt(), attempt(), attempt())
    assert sorted(results) == ["SES_TABLE_OCCUPIED", "SES_TABLE_OCCUPIED", "ok"]
    async with UnitOfWork() as s:
        rows = (await s.execute(select(TableSession))).scalars().all()
    assert len(rows) == 1 and rows[0].status == "OPEN"
    assert len(await _seats(rows[0].id)) == 4


async def test_lock_creates_capacity_seats_some_seated():
    """R1：按容量生成 4 个座位，前 3 个已入桌、从锁桌时计时，第 4 个是空座。"""
    t = await make_tables()
    out = await _lock(t.ids["T001"], 3)
    assert [(s.seq_no, s.status, s.origin) for s in out.seats] == [
        (1, "ACTIVE", "LOCK"),
        (2, "ACTIVE", "LOCK"),
        (3, "ACTIVE", "LOCK"),
        (4, "EMPTY", None),
    ]
    assert all(s.started_at == T0 for s in out.seats[:3]) and out.seats[3].started_at is None
    assert out.payer_user_id is None and out.initial_seat_count == 3
    assert await event_types() == ["TABLE_LOCKED"]


async def test_lock_with_payer_binds_first_seat():
    """Q1：锁桌时指定付款人，付款人同时绑定 1 号座位，其余已入桌座位挂在他名下。"""
    t = await make_tables()
    a = await customer("a")
    out = await _lock(t.ids["T001"], 3, payer_identity_code=await identity_code(a))
    assert out.payer_user_id == a.user_id
    assert out.seats[0].user_id == a.user_id and out.seats[0].started_at == T0
    assert all(s.payer_user_id == a.user_id for s in out.seats[:3])
    assert out.seats[3].payer_user_id is None  # 空座不挂付款人
    assert await event_types() == ["TABLE_LOCKED", "SEAT_CLAIMED"]


async def test_lock_rejects_maintenance_and_over_capacity():
    t = await make_tables()
    e = await _error(_lock(t.ids["T001"], 5))
    assert e.code == "SES_OVER_CAPACITY" and e.details == {"capacity": 4, "seat_count": 5}
    out = await _lock(t.ids["T001"], 5, allow_over_capacity=True)  # 店员二次确认后可超
    assert [s.status for s in out.seats] == ["ACTIVE"] * 5
    async with UnitOfWork() as s:
        table = await str_service.get_table(s, t.ids["T002"])
        await str_service.set_table_service(
            s,
            table.id,
            TableServiceIn(service_status="MAINTENANCE", reason="桌腿松动", version=table.version),
            actor=ACTOR,
        )
    assert (await _error(_lock(t.ids["T002"]))).code == "SES_TABLE_IN_MAINTENANCE"


async def test_ac02_join_unlocked_table_rejected():
    t = await make_tables()
    a = await customer("a")
    err = await _error(_join(t.tokens["T002"], a, uuid.uuid4()))
    assert err.code == "SES_TABLE_NOT_LOCKED"


async def test_join_with_bad_token_or_foreign_seat():
    t = await make_tables()
    one = await _lock(t.ids["T001"])
    await _lock(t.ids["T002"])
    a = await customer("a")
    assert (await _error(_join("NoSuchToken123", a, _no(one, 1)))).status_code == 404
    # 用 T002 的令牌绑定 T001 的座位：不行
    assert (await _error(_join(t.tokens["T002"], a, _no(one, 1)))).code == "SES_SEAT_NOT_FOUND"


async def test_ac03_bind_seated_inherits_bind_empty_starts_now():
    """8 人桌锁 4 人（10:00）→ 3 人绑定已入桌座位；10:30 第 5 人绑定空座，从 10:30 计时。"""
    t = await make_tables(big=True)
    out = await _lock(t.ids["T009"], 4)
    a, b, c = [await customer(n) for n in ("a", "b", "c")]
    for n, u in enumerate((a, b, c), start=1):
        advance(3)
        r = await _join(t.tokens["T009"], u, _no(out, n))
        assert r.seat.origin == "LOCK" and r.seat.started_at == T0
    advance(21)  # 10:30
    e = await customer("e")
    r = await _join(t.tokens["T009"], e, _no(out, 5))
    assert r.seat.origin == "JOIN" and r.seat.started_at == T0 + timedelta(minutes=30)
    seats = await _seats(out.id)
    companions = [s for s in seats if s.status == "ACTIVE" and s.user_id is None]
    assert [s.seq_no for s in companions] == [4]
    assert companions[0].payer_user_id == a.user_id  # 同行人挂在付款人名下
    assert [s.status for s in seats[5:]] == ["EMPTY"] * 3


async def test_ac04_new_joiner_does_not_change_existing_seats():
    t = await make_tables()
    out = await _lock(t.ids["T001"], 2)
    a, b = await customer("a"), await customer("b")
    await _join(t.tokens["T001"], a, _no(out, 1))
    await _join(t.tokens["T001"], b, _no(out, 2))
    before = {s.id: (s.started_at, s.user_id, s.payer_user_id) for s in await _seats(out.id)}
    advance(60)
    c = await customer("c")
    r = await _join(t.tokens["T001"], c, _no(out, 3))
    assert r.seat.started_at == T0 + timedelta(minutes=60) and not r.is_payer
    after = {s.id: (s.started_at, s.user_id, s.payer_user_id) for s in await _seats(out.id)}
    changed = {k for k in before if after[k] != before[k]}
    assert changed == {_no(out, 3)}  # 只有 3 号空座被绑定


async def test_ac05_first_joiner_becomes_payer():
    t = await make_tables()
    out = await _lock(t.ids["T001"], 3)
    a = await customer("a")
    r = await _join(t.tokens["T001"], a, _no(out, 2))
    assert r.is_payer
    seats = await _seats(out.id)
    assert all(s.payer_user_id == a.user_id for s in seats if s.status == "ACTIVE")
    assert await event_types() == ["TABLE_LOCKED", "SEAT_CLAIMED", "PAYER_CHANGED"]
    b = await customer("b")
    assert not (await _join(t.tokens["T001"], b, _no(out, 1))).is_payer


async def test_ac06_all_seats_taken():
    """4 个座位都已绑定：没有可选座位。加座位（店员超容量确认）在 T03。"""
    t = await make_tables()
    out = await _lock(t.ids["T001"], 2)
    for n, name in enumerate(("a", "b", "c", "d"), start=1):
        await _join(t.tokens["T001"], await customer(name), _no(out, n))
    e = await customer("e")
    for n in (1, 4):
        assert (await _error(_join(t.tokens["T001"], e, _no(out, n)))).code == "SES_SEAT_TAKEN"
        assert (await _error(_on_behalf(out.id, e, _no(out, n)))).code == "SES_SEAT_TAKEN"


async def test_join_on_behalf_binds_chosen_seat():
    t = await make_tables()
    out = await _lock(t.ids["T001"], 1)
    advance(10)
    a = await customer("a")
    res = await _on_behalf(out.id, a, _no(out, 2))
    seat = next(s for s in res.seats if s.seq_no == 2)
    assert seat.user_id == a.user_id and seat.origin == "JOIN"
    assert seat.started_at == T0 + timedelta(minutes=10)
    assert res.payer_user_id == a.user_id


async def test_ac07_one_billing_seat_per_user():
    t = await make_tables()
    one = await _lock(t.ids["T001"])
    two = await _lock(t.ids["T002"])
    a = await customer("a")
    await _join(t.tokens["T001"], a, _no(one, 1))
    err = await _error(_join(t.tokens["T002"], a, _no(two, 1)))
    assert err.code == "SES_ALREADY_SEATED" and "T001" in err.message
    # 本桌再绑另一个座位同样拒绝（前端看到已在本桌会直接进 C-06）
    assert (await _error(_join(t.tokens["T001"], a, _no(one, 2)))).code == "SES_ALREADY_SEATED"


async def test_ac07_concurrent_join_two_tables():
    t = await make_tables()
    one = await _lock(t.ids["T001"])
    two = await _lock(t.ids["T002"])
    a = await customer("a")

    async def attempt(code: str, seat_id: uuid.UUID) -> str:
        try:
            await _join(t.tokens[code], a, seat_id)
            return "ok"
        except AppError as e:
            return e.code

    results = await asyncio.gather(attempt("T001", _no(one, 1)), attempt("T002", _no(two, 1)))
    assert sorted(results) == ["SES_ALREADY_SEATED", "ok"]
    async with UnitOfWork() as s:
        mine = (await s.execute(select(Seat).where(Seat.user_id == a.user_id))).scalars().all()
    assert len(mine) == 1


async def test_two_customers_race_for_same_seat():
    t = await make_tables()
    out = await _lock(t.ids["T001"], 1)
    a, b = await customer("a"), await customer("b")

    async def attempt(p) -> str:  # type: ignore[no-untyped-def]
        try:
            await _join(t.tokens["T001"], p, _no(out, 1))
            return "ok"
        except AppError as e:
            return e.code

    results = await asyncio.gather(attempt(a), attempt(b))
    assert sorted(results) == ["SES_SEAT_TAKEN", "ok"]


async def test_seat_timeline_written():
    t = await make_tables()
    out = await _lock(t.ids["T001"], 1)
    await _join(t.tokens["T001"], await customer("a"), _no(out, 2))
    async with UnitOfWork() as s:
        rows = await s.execute(
            select(SeatEvent.seat_id, SeatEvent.type).where(SeatEvent.table_session_id == out.id)
        )
        timeline = sorted((r[0] == _no(out, 1), r[1]) for r in rows)
    # 1 号：锁桌入座、因第一个入桌者成为付款人而转挂；2 号：空座入座、绑定
    assert timeline == [
        (False, "ADDED"),
        (False, "CLAIMED"),
        (True, "ADDED"),
        (True, "PAYER_CHANGED"),
    ]
    assert await event_types() == ["TABLE_LOCKED", "SEAT_ADDED", "SEAT_CLAIMED", "PAYER_CHANGED"]
