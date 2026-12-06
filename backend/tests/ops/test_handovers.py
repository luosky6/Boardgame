"""S8b 交接班：S8b-AC-02、03。"""

from app.core.db import UnitOfWork
from app.ops.schemas import HandoverIn, StaffTicketIn
from app.ops.service import handovers, tickets
from app.plt.service import notify
from tests.iam.helpers import make_staff
from tests.ops.test_checklists import make_template
from tests.ops.test_tickets import act, drain
from tests.ses.helpers import advance, error, make_tables


async def test_handover_flow():
    t = await make_tables()
    _, x = await make_staff("x")
    _, y = await make_staff("y")
    await make_template()
    async with UnitOfWork() as s:
        mine = await tickets.staff_create(
            s, StaffTicketIn(type="TEACH", table_id=t.ids["T001"]), actor=x
        )
        await tickets.staff_create(s, StaffTicketIn(type="CLEAN"), actor=x)
    await act("claim", mine.id, x)
    async with UnitOfWork() as s:
        pre = await handovers.preview(s)
    assert len(pre.tickets) == 2 and len(pre.checklist) == 2 and pre.exceptions == []
    assert {tk.status for tk in pre.tickets} == {"OPEN", "IN_PROGRESS"}

    async with UnitOfWork() as s:
        h = await handovers.create(s, HandoverIn(note="T001 还在教"), actor=x)
    assert h.status == "PENDING" and h.mine and len(h.summary.tickets) == 2
    async with UnitOfWork() as s:
        e = await error(handovers.create(s, HandoverIn(), actor=y))
    assert e.code == "OPS_HANDOVER_PENDING"
    async with UnitOfWork() as s:
        e = await error(handovers.acknowledge(s, h.id, actor=x))
    assert e.code == "OPS_HANDOVER_SELF"
    async with UnitOfWork() as s:
        e = await error(handovers.cancel(s, h.id, actor=y))
    assert e.code == "OPS_NOT_HANDOVER_OWNER"
    await drain()
    async with UnitOfWork() as s:
        assert await notify.unread_count(s, y.staff_id) >= 1

    advance(1)
    async with UnitOfWork() as s:
        done = await handovers.acknowledge(s, h.id, actor=y)
    assert done.status == "ACKNOWLEDGED" and done.to_name
    async with UnitOfWork() as s:
        moved = await tickets.list_tickets(s, "mine", viewer=y)
    assert [m.id for m in moved] == [mine.id]
    await drain()
    async with UnitOfWork() as s:
        titles = [n["title"] for n in await notify.list_for_staff(s, x.staff_id)]
        listed = await handovers.list_handovers(s, viewer=y)
    assert "已有人接班" in titles
    assert listed[0].id == h.id and not listed[0].mine
    # 接完可以再交
    async with UnitOfWork() as s:
        again = await handovers.create(s, HandoverIn(), actor=y)
        out = await handovers.cancel(s, again.id, actor=y)
    assert out.status == "CANCELLED"
