"""S8b 教学记录与工作记录：S8b-AC-06、07。"""

from app.core.db import UnitOfWork
from app.ops.schemas import CheckIn, CompleteIn, StaffTicketIn
from app.ops.service import checklists, tickets, work
from tests.gam.helpers import make_copy, make_world
from tests.iam.helpers import make_staff
from tests.ops.test_checklists import make_template
from tests.ops.test_tickets import act
from tests.plt.helpers import client
from tests.ses.helpers import advance, error, make_tables


async def test_teach_and_work_report():
    t = await make_tables()
    w = await make_world()
    title, _, _ = await make_copy(w, "卡坦")
    _, x = await make_staff("x")
    tmpl = await make_template()
    async with UnitOfWork() as s:
        teach = await tickets.staff_create(
            s, StaffTicketIn(type="TEACH", table_id=t.ids["T001"]), actor=x
        )
        clean = await tickets.staff_create(s, StaffTicketIn(type="CLEAN"), actor=x)
    await act("claim", teach.id, x)
    await act("claim", clean.id, x)
    advance(20)
    async with UnitOfWork() as s:
        e = await error(tickets.complete(s, clean.id, CompleteIn(players=3), actor=x))
        assert e.code == "OPS_NOT_TEACHING"
        out = await tickets.complete(s, teach.id, CompleteIn(title_id=title.id, players=3), actor=x)
    assert out.teach_title_id == title.id and out.teach_players == 3
    advance(10)
    await act("complete", clean.id, x)
    async with UnitOfWork() as s:
        await checklists.check(s, tmpl.id, tmpl.items[0].key, CheckIn(done=True), actor=x)
        (today,) = await checklists.today(s)
        rep = await work.report(s, today.business_day, today.business_day)
    (row,) = rep.rows
    assert row.tickets_done == 2 and row.done_by_type == {"TEACH": 1, "CLEAN": 1}
    assert row.avg_handle_minutes == 25
    assert (row.teach_count, row.teach_players, row.teach_minutes) == (1, 3, 20)
    assert [c.label for c in row.teach_titles] == ["卡坦"]
    assert row.checklist_items == 1
    day = str(today.business_day)
    async with client(x) as c:
        mine = await c.get("/api/v1/ops/me/work", params={"start": day, "end": day})
        assert mine.status_code == 200 and mine.json()["rows"][0]["tickets_done"] == 2
        assert (
            await c.get("/api/v1/ops/work", params={"start": day, "end": day})
        ).status_code == 403
        r = await c.post(
            f"/api/v1/ops/tickets/{teach.id}/complete", headers={"Idempotency-Key": "c9"}
        )
        assert r.status_code == 409  # 已完成
