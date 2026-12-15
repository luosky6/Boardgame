"""S4-AC-01~07：入桌登记（含锁桌）、访客编号、店员绑定、顾客按编号绑定、解除与调换绑定。"""

import asyncio
from dataclasses import replace
from datetime import timedelta

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.ses import service
from app.ses.models import Seat, SeatEvent, TableSession
from app.ses.schemas import BindIn, SwapIn, UnbindIn
from app.str import service as str_service
from app.str.schemas import TableServiceIn, TableUpdate
from tests.ses.helpers import (
    CLERK,
    T0,
    advance,
    by_label,
    customer,
    error,
    event_types,
    identity_code,
    make_tables,
    outcome,
    register,
    self_bind,
)
from tests.str.helpers import ACTOR


async def _seats(session_id) -> list[Seat]:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        rows = await s.execute(
            select(Seat).where(Seat.table_session_id == session_id).order_by(Seat.seq_no)
        )
        return list(rows.scalars())


async def _staff_bind(seat_id, p):  # type: ignore[no-untyped-def]
    code = await identity_code(p)
    async with UnitOfWork() as s:
        return await service.bind_by_staff(s, seat_id, BindIn(identity_code=code), actor=CLERK)


# ---------- 入桌登记与锁桌 ----------


async def test_ac01_concurrent_register_one_session():
    """两个店员并发给同一张空闲桌登记：只有一个会话；失败的一方得到 SES_TABLE_OCCUPIED。"""
    t = await make_tables()
    results = await asyncio.gather(*(outcome(register(t.ids["T001"], 2)) for _ in range(3)))
    assert results.count("ok") >= 1
    assert set(results) <= {"ok", "SES_TABLE_OCCUPIED"}
    async with UnitOfWork() as s:
        sessions = (await s.execute(select(TableSession))).scalars().all()
    assert len(sessions) == 1 and sessions[0].status == "OPEN"
    seats = await _seats(sessions[0].id)
    assert len(seats) == 2 * results.count("ok")
    assert len({x.label for x in seats}) == len(seats)  # 编号不重复


async def test_register_free_table_locks_and_labels():
    t = await make_tables()
    out = await register(t.ids["T001"], 3)
    assert out.status == "OPEN" and out.active_count == 3 and not out.over_capacity
    assert [(x.seq_no, x.label, x.status, x.started_at, x.user_id) for x in out.seats] == [
        (1, "T1-01", "ACTIVE", T0, None),
        (2, "T1-02", "ACTIVE", T0, None),
        (3, "T1-03", "ACTIVE", T0, None),
    ]
    assert out.locked_at == T0
    assert await event_types() == ["TABLE_LOCKED"]


async def test_register_requires_lock_permission_on_free_table():
    t = await make_tables()
    no_lock = replace(CLERK, permissions=CLERK.permissions - {"ses.table.lock"})
    e = await error(register(t.ids["T001"], 1, actor=no_lock))
    assert e.status_code == 403
    await register(t.ids["T001"], 1)
    out = await register(t.ids["T001"], 1, actor=no_lock)  # 已锁定的桌只需 ses.seat.add
    assert out.active_count == 2


async def test_register_rejects_maintenance_table():
    t = await make_tables()
    async with UnitOfWork() as s:
        table = await str_service.get_table(s, t.ids["T002"])
        await str_service.set_table_service(
            s,
            table.id,
            TableServiceIn(service_status="MAINTENANCE", reason="桌腿松动", version=table.version),
            actor=ACTOR,
        )
    assert (await error(register(t.ids["T002"]))).code == "SES_TABLE_IN_MAINTENANCE"


async def test_label_uses_short_name():
    t = await make_tables()
    async with UnitOfWork() as s:
        table = await str_service.get_table(s, t.ids["T002"])
        await str_service.update_table(
            s,
            table.id,
            TableUpdate(
                code="T002",
                short_name="窗2",
                capacity=4,
                table_type_id=table.table_type_id,
                version=table.version,
            ),
            actor=ACTOR,
        )
    out = await register(t.ids["T002"], 2)
    assert [x.label for x in out.seats] == ["窗2-01", "窗2-02"]


async def test_ac03_binding_never_changes_start_time():
    """8 人桌 T009：10:00 登记 4 人，3 人按编号绑定；10:30 再登记 1 人并绑定。"""
    t = await make_tables(big=True)
    out = await register(t.ids["T009"], 4)
    users = [await customer(n) for n in ("a", "b", "c", "e")]
    for n, u in enumerate(users[:3], start=1):
        advance(3)
        mine = await self_bind(t.tokens["T009"], u, by_label(out, f"T9-0{n}"))
        assert mine.started_at == T0 and mine.label == f"T9-0{n}"
    advance(21)  # 10:30
    out = await register(t.ids["T009"], 1)
    mine = await self_bind(t.tokens["T009"], users[3], by_label(out, "T9-05"))
    assert mine.started_at == T0 + timedelta(minutes=30)
    seats = await _seats(out.id)
    assert [(x.label, x.started_at) for x in seats] == [
        ("T9-01", T0),
        ("T9-02", T0),
        ("T9-03", T0),
        ("T9-04", T0),
        ("T9-05", T0 + timedelta(minutes=30)),
    ]
    assert [x.label for x in seats if x.user_id is None] == ["T9-04"]  # 剩 1 个访客
    assert all(x.bound_by == "USER" for x in seats if x.user_id)


async def test_ac04_new_registration_keeps_others_and_hints_over_capacity():
    t = await make_tables()
    out = await register(t.ids["T001"], 4)
    await _staff_bind(by_label(out, "T1-01"), await customer("a"))
    before = {x.id: (x.started_at, x.user_id, x.label) for x in await _seats(out.id)}
    advance(40)
    out = await register(t.ids["T001"], 2)
    assert out.over_capacity and out.active_count == 6 and out.capacity == 4
    after = {x.id: (x.started_at, x.user_id, x.label) for x in await _seats(out.id)}
    assert all(after[k] == v for k, v in before.items())
    new = [x for x in out.seats if x.id not in before]
    assert [(x.label, x.started_at) for x in new] == [
        ("T1-05", T0 + timedelta(minutes=40)),
        ("T1-06", T0 + timedelta(minutes=40)),
    ]
    assert await event_types() == ["TABLE_LOCKED", "SEAT_BOUND", "SEAT_ADDED"]


# ---------- 店员绑定 ----------


async def test_ac05_staff_binds_at_registration_and_later():
    t = await make_tables()
    a, b = await customer("a"), await customer("b")
    out = await register(t.ids["T001"], 3, codes=[await identity_code(a)])
    first = out.seats[0]
    assert first.user_id == a.user_id and first.bound_by == "STAFF" and first.started_at == T0
    assert first.nickname is not None or first.user_code is not None
    advance(5)
    out = await _staff_bind(by_label(out, "T1-02"), b)
    second = next(x for x in out.seats if x.label == "T1-02")
    assert second.user_id == b.user_id and second.started_at == T0
    assert second.bound_at == T0 + timedelta(minutes=5)
    assert await event_types() == ["TABLE_LOCKED", "SEAT_BOUND", "SEAT_BOUND"]


async def test_register_with_bad_code_fails_entirely():
    t = await make_tables()
    a = await customer("a")
    code = await identity_code(a)
    e = await error(register(t.ids["T001"], 2, codes=[code, "bg:id:nonsense"]))
    assert e.code.startswith("IAM_")
    async with UnitOfWork() as s:
        assert (await s.execute(select(TableSession))).first() is None  # 没有留下一半
    assert (await error(register(t.ids["T001"], 1, codes=["x", "y"]))).code == "SES_TOO_MANY_CODES"


async def test_staff_bind_rejects_taken_seat():
    t = await make_tables()
    a, b = await customer("a"), await customer("b")
    out = await register(t.ids["T001"], 1, codes=[await identity_code(a)])
    e = await error(_staff_bind(out.seats[0].id, b))
    assert e.code == "SES_SEAT_TAKEN"


# ---------- 顾客绑定 ----------


async def test_ac02_customer_bind_unlocked_table_rejected():
    t = await make_tables()
    a = await customer("a")
    other = await register(t.ids["T001"], 1)
    e = await error(self_bind(t.tokens["T002"], a, other.seats[0].id))
    assert e.code == "SES_TABLE_NOT_LOCKED"


async def test_customer_bind_requires_matching_token():
    t = await make_tables()
    one = await register(t.ids["T001"], 1)
    await register(t.ids["T002"], 1)
    a = await customer("a")
    assert (await error(self_bind("NoSuchToken123", a, one.seats[0].id))).status_code == 404
    e = await error(self_bind(t.tokens["T002"], a, one.seats[0].id))  # 用 T002 的码绑 T001 的人
    assert e.code == "SES_SEAT_NOT_FOUND"


async def test_ac06_one_billing_player_per_user():
    t = await make_tables()
    one = await register(t.ids["T001"], 2)
    two = await register(t.ids["T002"], 1)
    a = await customer("a")
    await self_bind(t.tokens["T001"], a, by_label(one, "T1-01"))
    e = await error(self_bind(t.tokens["T002"], a, two.seats[0].id))
    assert e.code == "SES_ALREADY_SEATED" and "T001" in e.message
    e = await error(self_bind(t.tokens["T001"], a, by_label(one, "T1-02")))
    assert e.code == "SES_ALREADY_SEATED"
    assert (await error(_staff_bind(two.seats[0].id, a))).code == "SES_ALREADY_SEATED"


async def test_ac06_concurrent_bind_same_visitor():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    a, b = await customer("a"), await customer("b")
    results = await asyncio.gather(
        outcome(self_bind(t.tokens["T001"], a, out.seats[0].id)),
        outcome(self_bind(t.tokens["T001"], b, out.seats[0].id)),
    )
    assert sorted(results) == ["SES_SEAT_TAKEN", "ok"]


async def test_ac06_concurrent_bind_two_tables():
    t = await make_tables()
    one = await register(t.ids["T001"], 1)
    two = await register(t.ids["T002"], 1)
    a = await customer("a")
    results = await asyncio.gather(
        outcome(self_bind(t.tokens["T001"], a, one.seats[0].id)),
        outcome(self_bind(t.tokens["T002"], a, two.seats[0].id)),
    )
    assert sorted(results) == ["SES_ALREADY_SEATED", "ok"]
    async with UnitOfWork() as s:
        mine = (await s.execute(select(Seat).where(Seat.user_id == a.user_id))).scalars().all()
    assert len(mine) == 1


# ---------- 解除与调换绑定 ----------


async def _unbind(seat_id, reason="远程扫码绑错了"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.unbind(s, seat_id, UnbindIn(reason=reason), actor=CLERK)


async def _swap(a, b, reason="两人绑反了"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.swap_binding(s, SwapIn(seat_a=a, seat_b=b, reason=reason), actor=CLERK)


async def test_ac07_unbind_then_swap_keep_start_times():
    t = await make_tables()
    out = await register(t.ids["T001"], 3)
    advance(10)
    out2 = await register(t.ids["T001"], 1)  # T1-04 从 10:10 计时
    b = await customer("b")
    await self_bind(t.tokens["T001"], b, by_label(out, "T1-02"))

    out = await _unbind(by_label(out, "T1-02"))
    t2 = next(x for x in out.seats if x.label == "T1-02")
    assert t2.user_id is None and t2.status == "ACTIVE" and t2.started_at == T0

    await self_bind(t.tokens["T001"], b, by_label(out, "T1-02"))
    out = await _swap(by_label(out, "T1-02"), by_label(out2, "T1-04"))  # 一方是访客
    got = {x.label: (x.user_id, x.started_at) for x in out.seats}
    assert got["T1-02"] == (None, T0)
    assert got["T1-04"] == (b.user_id, T0 + timedelta(minutes=10))

    c = await customer("c")
    await self_bind(t.tokens["T001"], c, by_label(out, "T1-01"))
    out = await _swap(by_label(out, "T1-01"), by_label(out, "T1-04"))  # 双方都已绑定
    got = {x.label: x.user_id for x in out.seats}
    assert got["T1-01"] == b.user_id and got["T1-04"] == c.user_id

    async with UnitOfWork() as s:
        actions = (await s.execute(select(AuditLog.action, AuditLog.reason))).all()
        timeline = (
            await s.execute(select(SeatEvent.type).where(SeatEvent.table_session_id == out.id))
        ).scalars()
        kinds = sorted(set(timeline))
    assert sorted(a for a, _ in actions if a.startswith("ses.")) == [
        "ses.seat.swap_binding",
        "ses.seat.swap_binding",
        "ses.seat.unbind",
    ]
    assert all(r for a, r in actions if a.startswith("ses."))
    assert kinds == ["ADDED", "BOUND", "UNBOUND"]
    types = await event_types()
    assert types.count("SEAT_UNBOUND") == 1 + 1 + 2 and types.count("SEAT_BOUND") == 3 + 1 + 2


async def test_unbind_and_swap_rejections():
    t = await make_tables()
    one = await register(t.ids["T001"], 2)
    two = await register(t.ids["T002"], 1)
    assert (await error(_unbind(one.seats[0].id))).code == "SES_SEAT_NOT_BOUND"
    e = await error(_swap(one.seats[0].id, one.seats[1].id))
    assert e.code == "SES_SEAT_NOT_BOUND"
    a = await customer("a")
    await self_bind(t.tokens["T001"], a, one.seats[0].id)
    assert (await error(_swap(one.seats[0].id, two.seats[0].id))).code == "SES_SWAP_CROSS_TABLE"
    assert (await error(_swap(one.seats[0].id, one.seats[0].id))).status_code == 400


def test_register_cap_covers_reservation_and_party_limits() -> None:
    """登记人数上限不能小于预约人数、拼团人数配置允许的最大值，否则关联后会被截断。"""
    from app.rsv.schemas import RsvSettings
    from app.ses.schemas import REGISTER_MAX, RegisterIn

    def upper(model: type, field: str) -> int:
        meta = model.model_fields[field].metadata
        return next(m.le for m in meta if getattr(m, "le", None) is not None)

    assert REGISTER_MAX >= upper(RsvSettings, "max_party_size")
    assert REGISTER_MAX >= upper(RsvSettings, "party_max_size")
    RegisterIn(count=REGISTER_MAX)
