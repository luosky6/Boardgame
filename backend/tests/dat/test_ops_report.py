"""S13a 运营报表（S13a spec §7：S13a-AC-01~05）。

为了精确控制时刻，工单、异常、预约、拼团、登记直接写表；租借走服务。
"""

import uuid
from datetime import date, timedelta

from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.service import ops_report
from app.ops.models import ExceptionCase, ServiceTicket, UnmetDemand
from app.rsv.models import Party, Reservation
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, error, register
from tests.txn.helpers import MANAGER, setup_pricing

DAY = date(2026, 12, 5)
H = timedelta(hours=1)
M = timedelta(minutes=1)


async def report(first: date = DAY, last: date = DAY):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await ops_report.ops_report(s, first, last)


def ticket(typ: str, status: str, created, claimed=None, done=None) -> ServiceTicket:  # type: ignore[no-untyped-def]
    return ServiceTicket(
        id=new_id(),
        store_id=current_store_id(),
        type=typ,
        status=status,
        source="STAFF",
        created_at=created,
        claimed_at=claimed,
        done_at=done,
        cancelled_at=created + M if status == "CANCELLED" else None,
        status_at=created,
        version=1,
    )


def exc(typ: str, status: str, opened) -> ExceptionCase:  # type: ignore[no-untyped-def]
    return ExceptionCase(
        id=new_id(),
        store_id=current_store_id(),
        type=typ,
        status=status,
        ref_type="ORDER",
        ref_id=uuid.uuid4(),
        opened_at=opened,
        closed_at=None if status == "OPEN" else opened + H,
    )


def resv(status: str, start, arrived: bool = False) -> Reservation:  # type: ignore[no-untyped-def]
    return Reservation(
        id=new_id(),
        store_id=current_store_id(),
        start_at=start,
        end_at=start + 2 * H,
        party_size=4,
        status=status,
        status_at=start,
        created_at=start - 24 * H,
        version=1,
    )


def party(status: str, start, arrived: bool = False) -> Party:  # type: ignore[no-untyped-def]
    return Party(
        id=new_id(),
        store_id=current_store_id(),
        organizer_user_id=uuid.uuid4(),
        start_at=start,
        end_at=start + 2 * H,
        min_size=2,
        max_size=4,
        deadline_at=start - 2 * H,
        status=status,
        member_count=2,
        arrived_table_session_id=uuid.uuid4() if arrived else None,
        status_at=start,
        created_at=start - 24 * H,
        version=1,
    )


async def test_tickets_and_exceptions():
    """S13a-AC-01、02：工单计数与平均时长（含样本数）；异常按类型计数。"""
    await setup_pricing()
    async with UnitOfWork() as s:
        s.add_all(
            [
                ticket("CALL", "DONE", T0, T0 + 2 * M, T0 + 12 * M),
                ticket("CALL", "DONE", T0, T0 + 4 * M, T0 + 6 * M),
                ticket("CALL", "IN_PROGRESS", T0, T0 + 6 * M),
                ticket("CALL", "CANCELLED", T0),
                ticket("CLEAN", "OPEN", T0),
                ticket("CALL", "DONE", T0 + 30 * H, T0 + 30 * H, T0 + 31 * H),  # 区间外
                exc("DEBT", "OPEN", T0),
                exc("DEBT", "RESOLVED", T0),
                exc("DEBT", "DISMISSED", T0),
                exc("OVERTIME_SEAT", "RESOLVED", T0),
            ]
        )
    rep = await report()
    rows = {t.type: t for t in rep.tickets}
    call = rows["CALL"]
    assert (call.created, call.done, call.cancelled) == (4, 2, 1)
    assert (call.wait_minutes, call.wait_n) == (4.0, 3)  # (2 + 4 + 6) / 3
    assert (call.handle_minutes, call.handle_n) == (6.0, 2)  # (10 + 2) / 2
    clean = rows["CLEAN"]
    assert clean.created == 1 and clean.wait_minutes is None and clean.wait_n == 0
    ex = {e.type: e for e in rep.exceptions}
    assert ex["DEBT"].model_dump() == {
        "type": "DEBT",
        "opened": 3,
        "resolved": 1,
        "dismissed": 1,
        "still_open": 1,
    }
    assert ex["OVERTIME_SEAT"].opened == 1


async def test_reservations_parties_rates():
    """S13a-AC-03：到店率、成团率、拼团到店率；分母为 0 时为空。"""
    await setup_pricing()
    empty = await report()
    assert empty.reservations.arrival_rate.value is None
    assert empty.parties.form_rate.value is None
    async with UnitOfWork() as s:
        s.add_all(
            [
                resv("ARRIVED", T0),
                resv("ARRIVED", T0 + H),
                resv("NO_SHOW", T0),
                resv("CONFIRMED", T0 + 2 * H),  # 还没开始
                resv("CANCELLED", T0),
                party("COMPLETED", T0, arrived=True),
                party("COMPLETED", T0, arrived=False),  # 成团但没到店
                party("CANCELLED", T0),
                party("OPEN", T0 + H),
            ]
        )
    rep = await report()
    r = rep.reservations
    assert (r.valid, r.arrived, r.no_show, r.cancelled) == (4, 2, 1, 1)
    assert r.arrival_rate.value == 0.5
    p = rep.parties
    assert (p.created, p.formed, p.arrived, p.cancelled) == (4, 2, 1, 1)
    assert p.form_rate.value == 0.5 and p.arrival_rate.value == 0.5


async def test_unmet_and_rentals():
    """S13a-AC-04：未满足需求率 = 登记 ÷（登记 + 人次）；租借计数。"""
    tables = await setup_pricing("T001")
    await register(tables.ids["T001"], count=3)
    async with UnitOfWork() as s:
        for kind in ("TABLE_FULL", "TABLE_FULL", "GAME_UNAVAILABLE"):
            s.add(
                UnmetDemand(
                    id=new_id(),
                    store_id=current_store_id(),
                    kind=kind,
                    source="STAFF",
                    business_day=DAY,
                    party_size=2,
                    created_at=T0,
                )
            )
    # 租借：租出两盒，一盒归还
    from tests.gam.helpers import make_copy, make_world
    from tests.gam.test_rentals import give_back, rent
    from tests.ses.helpers import customer

    w = await make_world()
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    alice = await customer("alice")
    r1 = await rent(alice, c1.id)
    await rent(alice, c2.id)
    await give_back(r1)

    rep = await report()
    u = rep.unmet
    assert u.by_kind == {"TABLE_FULL": 2, "GAME_UNAVAILABLE": 1}
    assert (u.total, u.visits) == (3, 3) and u.rate.value == 0.5
    assert rep.rentals.model_dump() == {"rented": 2, "returned": 1, "lost": 0, "overdue_now": 0}


async def test_range_and_permission():
    """S13a-AC-05：区间不对 400；店员没有 dat.report.view 403。"""
    await setup_pricing()
    assert (await error(report(DAY, DAY - timedelta(days=1)))).code == "DAT_RANGE"
    assert (await error(report(DAY, DAY + timedelta(days=62)))).code == "DAT_RANGE"
    async with client(CLERK) as c:
        r = await c.get("/api/v1/dat/ops-report", params={"start": str(DAY), "end": str(DAY)})
        assert r.status_code == 403
    async with client(MANAGER) as c:
        r = await c.get("/api/v1/dat/ops-report", params={"start": str(DAY), "end": str(DAY)})
        assert r.status_code == 200 and r.json()["unmet"]["rate"]["value"] is None
