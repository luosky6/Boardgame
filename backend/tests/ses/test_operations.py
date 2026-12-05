"""S4-AC-08、09、11（移除部分）：备注、移除、修正开始时间、移空自动释放、编号接续。"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog, Outbox
from app.ses import service
from app.ses.models import SeatEvent, TableSession
from app.ses.schemas import CorrectStartIn, NoteIn, RemoveIn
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


async def _remove(*seat_ids, reason="多登记了一个人"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.remove_seats(
            s, RemoveIn(seat_ids=list(seat_ids), reason=reason), actor=CLERK
        )


async def _correct(started_at, *seat_ids, reason="登记晚了"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.correct_start(
            s,
            CorrectStartIn(seat_ids=list(seat_ids), started_at=started_at, reason=reason),
            actor=CLERK,
        )


async def _note(seat_id, note):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.set_note(s, seat_id, NoteIn(note=note), actor=CLERK)


async def test_note_set_and_clear():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    out = await _note(out.seats[0].id, "灰色外套")
    assert out.seats[0].note == "灰色外套"
    out = await _note(out.seats[0].id, "")
    assert out.seats[0].note is None
    async with UnitOfWork() as s:
        types = (await s.execute(select(SeatEvent.type))).scalars().all()
    assert sorted(types) == ["ADDED", "NOTE_CHANGED", "NOTE_CHANGED"]
    assert await event_types() == ["TABLE_LOCKED"]  # 备注不发事件


async def test_ac08_remove_not_billed_label_not_reused():
    t = await make_tables()
    out = await register(t.ids["T001"], 3)
    (res,) = await _remove(by_label(out, "T1-03"))
    removed = next(x for x in res.seats if x.label == "T1-03")
    assert removed.status == "REMOVED" and removed.close_type == "REMOVED"
    assert res.active_count == 2 and res.status == "OPEN"
    out = await register(t.ids["T001"], 1)
    assert [x.label for x in out.seats if x.status == "ACTIVE"] == ["T1-01", "T1-02", "T1-04"]
    async with UnitOfWork() as s:
        audits = (await s.execute(select(AuditLog.action, AuditLog.reason))).all()
    assert ("ses.seat.remove", "多登记了一个人") in audits
    assert await event_types() == ["TABLE_LOCKED", "SEAT_REMOVED", "SEAT_ADDED"]
    e = await error(_remove(by_label(out, "T1-03")))
    assert e.code == "SES_SEAT_NOT_ACTIVE"


async def test_ac11_remove_last_releases_and_labels_continue():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    a = await customer("a")
    await self_bind(t.tokens["T001"], a, out.seats[0].id)
    (res,) = await _remove(out.seats[0].id)
    assert res.status == "RELEASED" and res.release_reason == "ALL_CLOSED"
    assert await event_types() == ["TABLE_LOCKED", "SEAT_BOUND", "SEAT_REMOVED", "TABLE_RELEASED"]
    advance(30)
    again = await register(t.ids["T001"], 1)  # 同一营业日：编号接着流水号
    assert again.id != out.id and again.seats[0].label == "T1-02"
    # 移除后用户可以再绑定
    await self_bind(t.tokens["T001"], a, again.seats[0].id)


async def test_labels_restart_next_business_day():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    await _remove(out.seats[0].id)
    advance(24 * 60)
    again = await register(t.ids["T001"], 1)
    assert again.seats[0].label == "T1-01"
    assert again.seats[0].id != out.seats[0].id


async def test_ac09_correct_whole_table():
    t = await make_tables()
    out = await register(t.ids["T001"], 2)
    await register(t.ids["T001"], 1)
    advance(15)
    new = T0 - timedelta(minutes=15)
    out = (await _correct(new, *(x.id for x in out.seats)))[0]
    assert all(x.started_at == new for x in out.seats if x.label in ("T1-01", "T1-02"))
    assert next(x for x in out.seats if x.label == "T1-03").started_at == T0
    async with UnitOfWork() as s:
        audit = (
            await s.execute(select(AuditLog).where(AuditLog.action == "ses.seat.correct_start"))
        ).scalar_one()
        assert audit.reason == "登记晚了"
        ev = (
            await s.execute(select(Outbox).where(Outbox.event_type == "SEAT_START_CORRECTED"))
        ).scalar_one()
        assert ev.envelope["source_type"] == "STAFF_REPORTED"
        assert len(ev.payload["seat_ids"]) == 2


async def test_correct_start_bounds():
    t = await make_tables()
    out = await register(t.ids["T001"], 1)
    seat = out.seats[0].id
    e = await error(_correct(T0 + timedelta(minutes=1), seat))
    assert e.code == "SES_START_OUT_OF_RANGE" and e.status_code == 400
    # 营业日从上海 06:00 开始，即前一天 22:00 UTC
    e = await error(_correct(datetime(2026, 12, 4, 21, 59, tzinfo=UTC), seat))
    assert e.code == "SES_START_OUT_OF_RANGE"
    out = (await _correct(datetime(2026, 12, 4, 22, 0, tzinfo=UTC), seat))[0]
    assert out.seats[0].started_at == datetime(2026, 12, 4, 22, 0, tzinfo=UTC)
    await _remove(seat)
    async with UnitOfWork() as s:
        assert (await s.execute(select(TableSession.status))).scalar_one() == "RELEASED"
    assert (await error(_correct(T0, seat))).code == "SES_SEAT_NOT_ACTIVE"
