"""S8b 检查清单：S8b-AC-01。时钟冻结在 T0 = 上海 2026-12-05（周六）18:00。"""

import asyncio

from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.ops.models import ChecklistRun
from app.ops.schemas import CheckIn, ChecklistItemIn, ChecklistTemplateIn
from app.ops.service import checklists
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import customer, error, make_tables
from tests.txn.helpers import MANAGER


async def make_template(name: str = "开店检查", items: tuple[str, ...] = ("开灯", "擦桌子")):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await checklists.create_template(
            s,
            ChecklistTemplateIn(
                name=name, kind="OPEN", items=[ChecklistItemIn(text=t) for t in items]
            ),
            actor=MANAGER,
        )


async def tick(tid, key, actor, done=True, note=None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await checklists.check(s, tid, key, CheckIn(done=done, note=note), actor=actor)


async def test_check_items_snapshot_and_idempotent():
    await make_tables()
    _, x = await make_staff("x")
    _, y = await make_staff("y")
    t = await make_template()
    k1, k2 = (i.key for i in t.items)
    # 两个店员同时勾同一条 → 执行只建一次
    await asyncio.gather(tick(t.id, k1, x), tick(t.id, k1, y))
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(ChecklistRun)) == 1
    out = await tick(t.id, k1, x)  # 重复提交幂等
    assert out.started and out.done_count == 1
    out = await tick(t.id, k2, x, note="桌 3 有划痕")
    assert out.done_count == 2 and out.items[1].note == "桌 3 有划痕"
    assert out.items[1].staff_name
    out = await tick(t.id, k2, x, done=False)
    assert out.done_count == 1
    # 当天改模板文字、加条目 → 已开始的执行仍是快照
    async with UnitOfWork() as s:
        new = await checklists.update_template(
            s,
            t.id,
            ChecklistTemplateIn(
                name="开店",
                kind="OPEN",
                items=[ChecklistItemIn(key=k1, text="开灯和空调"), ChecklistItemIn(text="新条目")],
            ),
            actor=MANAGER,
        )
        assert new.items[0].key == k1 and new.items[1].key not in (k1, k2)
        (today,) = await checklists.today(s)
    assert today.name == "开店检查" and [i.text for i in today.items] == ["开灯", "擦桌子"]
    # 不在快照里的 key
    async with UnitOfWork() as s:
        e = await error(checklists.check(s, t.id, new.items[1].key, CheckIn(done=True), actor=x))
    assert e.code == "OPS_ITEM_NOT_FOUND"


async def test_inactive_and_permissions():
    await make_tables()
    _, x = await make_staff("x")
    t = await make_template()
    other = await make_template("闭店", ("锁门",))
    async with UnitOfWork() as s:
        await checklists.update_template(
            s,
            other.id,
            ChecklistTemplateIn(
                name="闭店", kind="CLOSE", items=[ChecklistItemIn(text="锁门")], active=False
            ),
            actor=MANAGER,
        )
        assert [c.name for c in await checklists.today(s)] == ["开店检查"]
        e = await error(
            checklists.check(s, other.id, other.items[0].key, CheckIn(done=True), actor=x)
        )
    assert e.code == "OPS_TEMPLATE_INACTIVE"
    async with client(x) as c:
        r = await c.post(
            f"/api/v1/ops/checklists/{t.id}/items/{t.items[0].key}",
            json={"done": True},
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 200 and r.json()["done_count"] == 1
        assert (await c.get("/api/v1/ops/checklist-templates")).status_code == 403
    alice = await customer("alice")
    async with client(alice) as c:
        assert (await c.get("/api/v1/ops/checklists/today")).status_code == 403
