"""S8a 异常中心：S8a-AC-06、07。时钟冻结在 T0 = 上海 2026-12-05（周六）18:00，次日 02:00 打烊。"""

from sqlalchemy import select

from app.core.config import Settings
from app.core.db import UnitOfWork
from app.ops import hooks as _ops_hooks  # noqa: F401 — 异常订阅
from app.ops.models import ExceptionCase
from app.ops.schemas import OpsSettings
from app.ops.service import exceptions
from app.ops.service import settings as ops_settings
from app.plt.dispatcher import Dispatcher
from app.plt.models import AuditLog
from app.ses import service as ses
from app.ses.schemas import CloseSeatsIn, RemoveIn
from app.txn.service import orders
from tests.mbr.helpers import pay_offline
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, advance, customer, error, identity_code, register
from tests.txn.helpers import MANAGER, setup_pricing


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def opened() -> list:  # type: ignore[type-arg]
    async with UnitOfWork() as s:
        return await exceptions.list_exceptions(s, "open")


async def overtime() -> int:
    async with UnitOfWork() as s:
        return await exceptions.check_overtime(s)


# ---------- S8a-AC-06 ----------


async def test_debt_opens_and_auto_resolves():
    t = await setup_pricing()
    alice = await customer("alice")
    sess = await register(t.ids["T001"], 1, [await identity_code(alice)])
    advance(60)
    async with UnitOfWork() as s:
        await ses.close_with_debt(
            s, CloseSeatsIn(seat_ids=[sess.seats[0].id], reason="没结账走了"), actor=MANAGER
        )
    await drain()
    await drain()  # 重复处理幂等
    rows = await opened()
    assert len(rows) == 1
    case = rows[0]
    assert case.type == "DEBT" and case.table_code == "T001" and case.amount_fen
    async with UnitOfWork() as s:
        debts = await orders.list_debts(s, alice.user_id)
    assert case.ref_id == debts[0].id
    await pay_offline(debts[0].id, debts[0].total_fen)
    await drain()
    assert await opened() == []
    async with UnitOfWork() as s:
        recent = await exceptions.list_exceptions(s, "recent")
    assert [r.status for r in recent] == ["RESOLVED"]


async def test_write_off_opens_bad_debt():
    t = await setup_pricing()
    sess = await register(t.ids["T001"], 1)
    advance(30)
    async with UnitOfWork() as s:
        await ses.write_off(
            s, CloseSeatsIn(seat_ids=[sess.seats[0].id], reason="找不到人"), actor=MANAGER
        )
    await drain()
    rows = await opened()
    assert [r.type for r in rows] == ["BAD_DEBT"]


# ---------- S8a-AC-07 ----------


async def test_overtime_at_close_and_dismiss():
    t = await setup_pricing()
    one = await register(t.ids["T001"], 2)
    await register(t.ids["T002"], 1)
    assert await overtime() == 0  # 还没打烊
    advance(8 * 60 + 1)  # 02:01
    assert await overtime() == 2
    assert await overtime() == 0  # 每个会话只开一次
    rows = {r.table_code: r for r in await opened()}
    assert set(rows) == {"T001", "T002"} and rows["T001"].detail["reason"] == "CLOSE"
    # T001 的玩家都走了 → 自动关闭
    async with UnitOfWork() as s:
        await ses.remove_seats(
            s, RemoveIn(seat_ids=[x.id for x in one.seats], reason="测试"), actor=CLERK
        )
    await drain()
    rows = {r.table_code: r for r in await opened()}
    assert set(rows) == {"T002"}
    # 手工关闭要原因；关闭后定时任务不再打开
    async with client(CLERK) as c:
        r = await c.post(
            f"/api/v1/ops/exceptions/{rows['T002'].id}/dismiss",
            json={},
            headers={"Idempotency-Key": "d1"},
        )
        assert r.status_code == 422
        r = await c.post(
            f"/api/v1/ops/exceptions/{rows['T002'].id}/dismiss",
            json={"reason": "顾客说明天来结"},
            headers={"Idempotency-Key": "d2"},
        )
        assert r.status_code == 200 and r.json()["status"] == "DISMISSED"
    assert await overtime() == 0
    assert await opened() == []
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog).where(AuditLog.action == "ops.exception.dismiss"))
        e = await error(exceptions.dismiss(s, rows["T002"].id, "再关", actor=CLERK))
    assert e.code == "OPS_EXCEPTION_CLOSED"


async def test_overtime_hours_option():
    t = await setup_pricing()
    await register(t.ids["T001"], 1)
    async with UnitOfWork() as s:
        await ops_settings.put_settings(s, OpsSettings(overtime_hours=3), actor=MANAGER)
    advance(2 * 60)
    assert await overtime() == 0
    advance(61)
    assert await overtime() == 1
    async with UnitOfWork() as s:
        row = (await s.execute(select(ExceptionCase))).scalar_one()
    assert row.detail["reason"] == "HOURS"


async def test_customer_cannot_see_exceptions():
    alice = await customer("alice")
    async with client(alice) as c:
        assert (await c.get("/api/v1/ops/exceptions")).status_code == 403
        assert (await c.get("/api/v1/ops/tickets")).status_code == 403
