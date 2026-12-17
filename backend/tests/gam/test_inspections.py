"""S13c 配件检查（S13c spec §6：S13c-AC-04、05）。"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import MaintenanceRecord, TablePlacement
from app.gam.schemas import (
    CopyStatusIn,
    InspectionCancelIn,
    InspectionCompleteIn,
    InspectionSettings,
    ManifestIn,
)
from app.gam.service import copies, inspections, upkeep
from tests.gam.helpers import CLERK, MANAGER, make_copy, make_world
from tests.gam.test_placements import detail, place
from tests.plt.helpers import client
from tests.ses.helpers import T0, customer, error, make_tables, register

pytestmark = pytest.mark.asyncio


async def settings(**kw) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await inspections.put_settings(s, InspectionSettings(**kw), actor=MANAGER)


async def sweep() -> int:
    async with UnitOfWork() as s:
        return await inspections.sweep(s)


async def open_tasks():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await inspections.list_tasks(s)


async def used(copy_id: uuid.UUID, times: int) -> None:
    """直接写在桌记录（GAM 自己的表），模拟被拿上桌过几次。"""
    async with UnitOfWork() as s:
        for i in range(times):
            at = clock.now() - timedelta(hours=times - i)
            s.add(
                TablePlacement(
                    id=new_id(),
                    store_id=current_store_id(),
                    copy_id=copy_id,
                    table_session_id=uuid.uuid4(),
                    table_id=uuid.uuid4(),
                    placed_at=at,
                    placed_by_type="STAFF",
                    ended_at=at + timedelta(minutes=30),
                    end_reason="RESHELVED",
                )
            )


async def complete(task_id: uuid.UUID, actor=CLERK, **kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await inspections.complete(s, task_id, InspectionCompleteIn(**kw), actor=actor)


@pytest.fixture
async def world():  # type: ignore[no-untyped-def]
    tables = await make_tables("T001")
    return tables, await make_world()


async def test_sweep_by_uses_and_days(world) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-04：次数达到生成一条、不重复；关闭不生成；上限；按天数；非在架跳过。"""
    _, w = world
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    _, _, c3 = await make_copy(w, "花砖物语")
    await used(c1.id, 3)
    await used(c2.id, 1)
    await used(c3.id, 5)
    async with UnitOfWork() as s:
        d3 = await copies.get_copy(s, c3.id)
        await copies.change_status(
            s,
            c3.id,
            CopyStatusIn(status="MAINTENANCE", reason="坏了", version=d3.version),
            actor=CLERK,
        )
    await settings(enabled=False, every_uses=2)
    assert await sweep() == 0
    await settings(every_uses=2)
    assert await sweep() == 1
    (t,) = await open_tasks()
    assert (t.copy_id, t.reason, t.uses_at_create, t.title_name) == (c1.id, "USAGE", 3, "卡坦")
    assert await sweep() == 0  # 已有未完成任务
    await used(c2.id, 1)
    await settings(every_uses=2, max_open=1)
    assert await sweep() == 0  # 达到上限
    await settings(every_uses=2, max_open=5)
    assert await sweep() == 1
    # 按天数：入库 40 天后，没检查过的在架库存（花砖在维修中，跳过）
    _, _, c4 = await make_copy(w, "璀璨宝石二号")
    await settings(every_uses=0, every_days=30, max_open=10)
    # 库存入库时间取数据库 now()（真实时间），不跟冻结时钟走；以两者较晚者为起点，避免测试随日期过期
    clock.set_clock(clock.FrozenClock(max(T0, datetime.now(UTC)) + timedelta(days=40)))
    assert await sweep() == 1
    assert {t.copy_id: t.reason for t in await open_tasks()}[c4.id] == "AGE"


async def test_complete_cancel_manual(world) -> None:  # type: ignore[no-untyped-def]
    """S13c-AC-05：完好重置计数；缺件送修；在桌 409；重复完成 409；取消；手动重复 409；权限。"""
    tables, w = world
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    async with UnitOfWork() as s:
        await upkeep.set_manifest(
            s,
            c2.id,
            ManifestIn(items=[{"name": "宝石", "qty": 40}], version=0),
            actor=MANAGER,  # type: ignore[list-item]
        )
    await used(c1.id, 2)
    async with client(CLERK) as c:
        r = await c.post(
            f"/api/v1/gam/copies/{c1.id}/inspections", headers={"Idempotency-Key": "i1"}
        )
        assert r.status_code == 201
        t1 = r.json()
        assert t1["reason"] == "MANUAL" and t1["uses_at_create"] == 2
        r = await c.post(
            f"/api/v1/gam/copies/{c1.id}/inspections", headers={"Idempotency-Key": "i2"}
        )
        assert r.status_code == 409 and r.json()["code"] == "GAM_INSPECTION_OPEN"
        r = await c.post(
            f"/api/v1/gam/inspections/{t1['id']}/complete",
            json={"result": "MISSING"},
            headers={"Idempotency-Key": "i3"},
        )
        assert r.status_code == 422  # 缺件必须写说明
    done = await complete(uuid.UUID(t1["id"]), result="OK")
    assert done.status == "DONE" and done.result == "OK"
    assert (await detail(c1.id)).status == "ON_SHELF"
    async with UnitOfWork() as s:
        assert await inspections.uses_since(s, c1.id) == 0
    assert (await error(complete(done.id, result="OK"))).code == "GAM_INSPECTION_DONE"

    # 缺件：送修并开维修记录
    async with UnitOfWork() as s:
        t2 = await inspections.create_manual(s, c2.id, actor=CLERK)
    assert [i.name for i in t2.manifest] == ["宝石"]
    out = await complete(t2.id, result="MISSING", note="少了两颗", missing=["宝石"])
    assert out.result == "MISSING" and out.missing == ["宝石"]
    assert (await detail(c2.id)).status == "MAINTENANCE"
    async with UnitOfWork() as s:
        rec = await s.scalar(select(MaintenanceRecord).where(MaintenanceRecord.copy_id == c2.id))
    assert rec is not None and "少了两颗" in rec.description and "宝石" in rec.description

    # 在桌时不能完成；取消
    await register(tables.ids["T001"])
    async with UnitOfWork() as s:
        t3 = await inspections.create_manual(s, c1.id, actor=CLERK)
    await place(c1.id, tables.ids["T001"])
    assert (await error(complete(t3.id, result="OK"))).code == "GAM_INSPECTION_COPY_BUSY"
    async with UnitOfWork() as s:
        cancelled = await inspections.cancel(
            s, t3.id, InspectionCancelIn(reason="刚检查过"), actor=CLERK
        )
    assert cancelled.status == "CANCELLED"

    alice = await customer("alice")
    async with client(alice) as c:
        r = await c.post(
            f"/api/v1/gam/copies/{c1.id}/inspections", headers={"Idempotency-Key": "i9"}
        )
        assert r.status_code == 403
        assert (await c.get("/api/v1/gam/inspections")).status_code == 403
