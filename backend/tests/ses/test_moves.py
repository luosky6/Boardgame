"""S4-AC-10、11（移走部分）：换桌、合桌、拆桌与自动释放；停用 / 注销钩子。"""

from dataclasses import replace

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.iam import service as iam_service
from app.ses import service
from app.ses.models import SeatEvent, TableSession
from app.ses.schemas import MoveIn, RemoveIn
from app.str import service as str_service
from app.str.schemas import TableServiceIn
from tests.ses.helpers import (
    CLERK,
    T0,
    advance,
    by_label,
    customer,
    error,
    event_types,
    make_tables,
    register,
    self_bind,
)
from tests.str.helpers import ACTOR


async def _move(target, *seat_ids, actor=CLERK):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.move_seats(
            s, MoveIn(seat_ids=list(seat_ids), target_table_id=target), actor=actor
        )


async def _maintain(table_id, status="MAINTENANCE"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        table = await str_service.get_table(s, table_id)
        return await str_service.set_table_service(
            s,
            table.id,
            TableServiceIn(service_status=status, reason="维修", version=table.version),
            actor=ACTOR,
        )


async def test_ac10_split_then_merge_back():
    t = await make_tables()
    out = await register(t.ids["T001"], 4)
    a, b = await customer("a"), await customer("b")
    await self_bind(t.tokens["T001"], a, by_label(out, "T1-01"))
    await self_bind(t.tokens["T001"], b, by_label(out, "T1-03"))
    advance(20)

    res = await _move(t.ids["T002"], by_label(out, "T1-03"), by_label(out, "T1-04"))  # 拆桌
    assert res.released_session_ids == []
    tgt = res.target
    assert tgt.table_id == t.ids["T002"] and tgt.locked_at == T0.replace(minute=20)
    assert [(x.label, x.started_at, x.user_id, x.seq_no) for x in tgt.seats] == [
        ("T1-03", T0, b.user_id, 1),
        ("T1-04", T0, None, 2),
    ]
    # 移走的玩家在 T002 上仍可按编号找到；后登记的人在 T002 从 T2-01 编起
    added = await register(t.ids["T002"], 1)
    assert [x.label for x in added.seats] == ["T1-03", "T1-04", "T2-01"]

    res = await _move(t.ids["T001"], *(x.id for x in added.seats))  # 合回
    assert res.released_session_ids == [tgt.id]
    back = res.target
    assert back.id == out.id
    assert sorted((x.label, x.started_at) for x in back.seats if x.status == "ACTIVE") == [
        ("T1-01", T0),
        ("T1-02", T0),
        ("T1-03", T0),
        ("T1-04", T0),
        ("T2-01", T0.replace(minute=20)),
    ]
    async with UnitOfWork() as s:
        released = await s.get(TableSession, tgt.id)
        assert released is not None
        assert released.status == "RELEASED" and released.release_reason == "MOVED_OUT"
        moves = (
            await s.execute(select(SeatEvent.type).where(SeatEvent.type.like("MOVED_%")))
        ).scalars()
        assert sorted(moves) == ["MOVED_IN"] * 5 + ["MOVED_OUT"] * 5
    assert await event_types() == [
        "TABLE_LOCKED",
        "SEAT_BOUND",
        "SEAT_BOUND",
        "TABLE_LOCKED",
        "SEATS_MOVED",
        "SEAT_ADDED",
        "SEATS_MOVED",
        "TABLE_RELEASED",
    ]


async def test_move_from_several_tables_and_release_each():
    t = await make_tables("T001", "T002", "T003")
    one = await register(t.ids["T001"], 1)
    two = await register(t.ids["T002"], 1)
    res = await _move(t.ids["T003"], one.seats[0].id, two.seats[0].id)
    assert sorted(res.released_session_ids) == sorted([one.id, two.id])
    assert [x.label for x in res.target.seats] == ["T1-01", "T2-01"]


async def test_move_rejections():
    t = await make_tables("T001", "T002", "T003")
    out = await register(t.ids["T001"], 2)
    e = await error(_move(t.ids["T001"], out.seats[0].id))
    assert e.code == "SES_MOVE_SAME_TABLE" and e.status_code == 400
    await _maintain(t.ids["T003"])
    assert (await error(_move(t.ids["T003"], out.seats[0].id))).code == "SES_TABLE_IN_MAINTENANCE"
    no_lock = replace(CLERK, permissions=CLERK.permissions - {"ses.table.lock"})
    assert (await error(_move(t.ids["T002"], out.seats[0].id, actor=no_lock))).status_code == 403
    async with UnitOfWork() as s:
        await service.remove_seats(
            s, RemoveIn(seat_ids=[out.seats[1].id], reason="错"), actor=CLERK
        )
    assert (await error(_move(t.ids["T002"], out.seats[1].id))).code == "SES_SEAT_NOT_ACTIVE"


async def test_maintenance_blocked_while_open():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    e = await error(_maintain(t.ids["T001"]))
    assert e.code == "STR_TABLE_IN_USE"
    await _move(t.ids["T002"], out.seats[0].id)
    await _maintain(t.ids["T001"])  # 移空后可以停用


async def test_account_deletion_blocked_while_playing():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    a = await customer("a")
    await self_bind(t.tokens["T001"], a, out.seats[0].id)
    async with UnitOfWork() as s:
        reasons = await iam_service.delete_account(s, principal=a)
    assert any("计时中" in r for r in reasons)
    assert reasons == ["你正在计时中，请先到前台结账再注销"]
    assert reasons[0].code == "SES_PLAYING"  # type: ignore[attr-defined]
