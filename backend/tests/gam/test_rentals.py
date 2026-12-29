"""S12b 租借（S12b spec §7：S12b-AC-01~08）。"""

import asyncio
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 ORDER_PAID
from app.gam import service
from app.gam.models import MaintenanceRecord
from app.gam.schemas import (
    CopyStatusIn,
    PlaceIn,
    RentalCancelIn,
    RentalExtendIn,
    RentalIn,
    RentalLostIn,
    RentalOut,
    RentalReturnIn,
    RentalSettings,
)
from app.gam.service import rentals
from app.ops import hooks as _ops_hooks  # noqa: F401 — 逾期异常
from app.ops.models import ExceptionCase
from app.plt.dispatcher import Dispatcher
from app.plt.service import notify
from app.txn.service import orders as txn_orders
from app.txn.service import pay, reports
from tests.gam.helpers import MANAGER, make_copy, make_world
from tests.mbr.helpers import pay_offline
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, customer, error, identity_code, register
from tests.txn.helpers import setup_pricing

pytestmark = pytest.mark.asyncio
DAY = timedelta(hours=24)


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def settings(**kw: object) -> None:
    async with UnitOfWork() as s:
        await rentals.put_settings(s, RentalSettings(**kw), actor=MANAGER)  # type: ignore[arg-type]


async def rent(p, copy_id: uuid.UUID, days: int = 3, actor=CLERK) -> RentalOut:  # type: ignore[no-untyped-def]
    code = await identity_code(p)
    async with UnitOfWork() as s:
        return await rentals.create(
            s, RentalIn(copy_id=copy_id, identity_code=code, days=days), actor=actor
        )


async def get(rid: uuid.UUID) -> RentalOut:
    async with UnitOfWork() as s:
        return await rentals.detail(s, rid, principal=MANAGER)


async def copy_status(copy_id: uuid.UUID) -> str:
    async with UnitOfWork() as s:
        return (await service.get_copy(s, copy_id)).status


async def sweep() -> int:
    async with UnitOfWork() as s:
        return await rentals.sweep(s)


async def give_back(r: RentalOut, condition: str = "OK", note=None, damage: int = 0) -> RentalOut:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await rentals.return_(
            s,
            r.id,
            RentalReturnIn(condition=condition, note=note, damage_fen=damage, version=r.version),  # type: ignore[arg-type]
            actor=CLERK,
        )


async def overdue_case(rid: uuid.UUID) -> str | None:
    async with UnitOfWork() as s:
        row = await s.scalar(
            select(ExceptionCase)
            .where(ExceptionCase.type == "RENTAL_OVERDUE", ExceptionCase.ref_id == rid)
            .order_by(ExceptionCase.opened_at.desc())
        )
        return row.status if row else None


def sent(template: str) -> list[notify.Sent]:
    return [m for m in notify.mock_sent() if m.template == template]


def at(delta: timedelta) -> None:
    clock.set_clock(clock.FrozenClock(T0 + delta))


@pytest.fixture
async def world():  # type: ignore[no-untyped-def]
    tables = await setup_pricing("T001")
    w = await make_world()
    return tables, w


# ---------- S12b-AC-01 ----------


async def test_rent_without_deposit_blocks_copy(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-01：不收押金直接生效；已租出的库存不能再租、登记在桌、送修。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    alice, bob = await customer("alice"), await customer("bob")
    r = await rent(alice, copy.id)
    assert r.status == "ACTIVE" and r.deposit_fen == 0 and r.deposit_status is None
    assert r.started_at == T0 and r.due_at == T0 + 3 * DAY
    assert r.title_name == "卡坦" and r.user_code is not None
    assert await copy_status(copy.id) == "RENTED"

    assert (await error(rent(bob, copy.id))).code == "GAM_COPY_NOT_RENTABLE"
    await register(tables.ids["T001"])
    async with UnitOfWork() as s:
        e = await error(
            service.place(s, copy.id, PlaceIn(table_id=tables.ids["T001"]), actor=CLERK)
        )
    assert e.code == "GAM_COPY_NOT_PLACEABLE"
    async with UnitOfWork() as s:
        detail = await service.get_copy(s, copy.id)
        e = await error(
            service.change_status(
                s,
                copy.id,
                CopyStatusIn(status="MAINTENANCE", version=detail.version),
                actor=MANAGER,
            )
        )
    assert e.code == "GAM_STATUS_TRANSITION"


# ---------- S12b-AC-02 ----------


async def test_rent_preconditions(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-02：同时租借数、租期越界、关闭租借时拒绝（欠款见 AC-06 用例）。"""
    _, w = world
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    alice = await customer("alice")
    await settings(max_active_per_user=1, max_days=7, default_days=3)
    assert (await error(rent(alice, c1.id, days=8))).code == "GAM_RENTAL_DAYS"
    await rent(alice, c1.id)
    assert (await error(rent(alice, c2.id))).code == "GAM_RENTAL_TOO_MANY"
    await settings(enabled=False)
    bob = await customer("bob")
    assert (await error(rent(bob, c2.id))).code == "GAM_RENTAL_DISABLED"
    await settings(max_active_per_user=5, max_days=7, default_days=3)
    code = await identity_code(bob)  # S45-AC-01：租出后会员码作废
    data = RentalIn(copy_id=c2.id, identity_code=code, days=3)
    async with UnitOfWork() as s:
        await rentals.create(s, data, actor=CLERK)
    async with UnitOfWork() as s:
        e = await error(rentals.create(s, data, actor=CLERK))
    assert e.code == "IAM_IDENTITY_CODE_EXPIRED"


# ---------- S12b-AC-03 ----------


async def test_deposit_pending_paid_expired_cancelled(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-03：收押金时先待付，付清后生效、到期从付清算起；过期未付自动取消；店员取消。"""
    _, w = world
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    _, _, c3 = await make_copy(w, "花砖物语")
    alice = await customer("alice")
    await settings(deposit_fen=10000, max_active_per_user=5)

    r = await rent(alice, c1.id)
    assert r.status == "PENDING" and r.deposit_status == "QUOTED" and r.deposit_pay_code
    assert r.due_at is None and await copy_status(c1.id) == "RENTED"
    at(timedelta(minutes=2))
    await pay_offline(await _deposit_order(r.id), 10000)
    await drain()
    got = await get(r.id)
    assert got.status == "ACTIVE" and got.deposit_status == "PAID"
    assert got.started_at == T0 + timedelta(minutes=2)
    assert got.due_at == T0 + timedelta(minutes=2) + 3 * DAY

    # 店员取消待付的：押金订单作废，库存回到在架
    at(timedelta(minutes=3))
    r2 = await rent(alice, c2.id)
    async with UnitOfWork() as s:
        out = await rentals.cancel(s, r2.id, RentalCancelIn(reason="顾客改主意"), actor=CLERK)
    assert out.status == "CANCELLED" and out.deposit_status == "VOIDED"
    assert await copy_status(c2.id) == "ON_SHELF"

    # 押金报价过期没付 → 定时任务取消
    r3 = await rent(alice, c3.id)
    at(timedelta(hours=3))
    assert await sweep() == 1
    got = await get(r3.id)
    assert got.status == "CANCELLED" and got.cancel_reason == "押金未支付"
    assert await copy_status(c3.id) == "ON_SHELF"

    # 押金收款不计入经营收入
    async with UnitOfWork() as s:
        rep = await reports.daily(s, date(2026, 12, 5), date(2026, 12, 5))
    assert rep.days[0].revenue_fen == 0 and rep.days[0].collected == {"CASH": 10000}


async def test_deposit_abandoned_payment_released(world) -> None:  # type: ignore[no-untyped-def]
    """S28a-AC-06：顾客发起租借押金支付后离开；支付超时关闭后，租借取消、库存回到在架。"""
    _, w = world
    _, _, c = await make_copy(w, "卡坦")
    alice = await customer("alice")
    await settings(deposit_fen=10000)
    r = await rent(alice, c.id)
    async with UnitOfWork() as s:
        await pay.initiate(s, r.deposit_pay_code, user=alice)  # type: ignore[arg-type]
    at(timedelta(hours=3))
    assert await sweep() == 0
    async with UnitOfWork() as s:
        assert await pay.sweep_overdue(s) == 1
    assert await sweep() == 1
    assert (await get(r.id)).status == "CANCELLED"
    assert await copy_status(c.id) == "ON_SHELF"


async def _deposit_order(rid: uuid.UUID) -> uuid.UUID:
    async with UnitOfWork() as s:
        row = await rentals._load(s, rid)
        assert row.deposit_order_id is not None
        return row.deposit_order_id


# ---------- S12b-AC-04 ----------


async def test_remind_overdue_extend(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-04：到期前提醒一次；过期 → OVERDUE + 异常 + 通知；延期回到 ACTIVE、异常关闭。"""
    _, w = world
    _, _, copy = await make_copy(w)
    alice = await customer("alice")
    r = await rent(alice, copy.id)
    before_soon, before_over = len(sent("RENTAL_DUE_SOON")), len(sent("RENTAL_OVERDUE"))

    at(2 * DAY)  # 离到期 24 小时
    assert await sweep() == 1
    at(2 * DAY + timedelta(hours=1))
    assert await sweep() == 0
    assert len(sent("RENTAL_DUE_SOON")) == before_soon + 1
    assert sent("RENTAL_DUE_SOON")[-1].user_ids == (alice.user_id,)

    at(3 * DAY + timedelta(minutes=5))
    assert await sweep() == 1
    await drain()
    got = await get(r.id)
    assert got.status == "OVERDUE"
    assert await overdue_case(r.id) == "OPEN"
    assert len(sent("RENTAL_OVERDUE")) == before_over + 1
    async with client(MANAGER) as c:
        cases = (await c.get("/api/v1/ops/exceptions", params={"view": "open"})).json()
    assert [(x["type"], x["ref_type"]) for x in cases] == [("RENTAL_OVERDUE", "RENTAL")]

    # 总租期上限：从生效起最多 14 天
    async with UnitOfWork() as s:
        e = await error(
            rentals.extend(s, r.id, RentalExtendIn(days=12, version=got.version), actor=CLERK)
        )
    assert e.code == "GAM_RENTAL_DAYS"
    async with UnitOfWork() as s:
        out = await rentals.extend(
            s, r.id, RentalExtendIn(days=2, version=got.version), actor=CLERK
        )
    assert out.status == "ACTIVE" and out.due_at == clock.now() + 2 * DAY
    assert out.days == 6
    await drain()
    assert await overdue_case(r.id) == "RESOLVED"
    # 延期后重新允许提醒一次
    at(4 * DAY + timedelta(hours=10))
    assert await sweep() == 1


# ---------- S12b-AC-05 ----------


async def test_return_ok_no_fee_refunds_deposit(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-05：完好、未逾期、费用全 0 → 不生成订单，押金全额退回，库存在架。"""
    _, w = world
    _, _, copy = await make_copy(w)
    alice = await customer("alice")
    await settings(deposit_fen=5000)
    r = await rent(alice, copy.id)
    await pay_offline(await _deposit_order(r.id), 5000)
    await drain()
    at(DAY)
    r = await get(r.id)
    out = await give_back(r)
    assert out.status == "RETURNED" and out.condition == "OK"
    assert out.fee_order_id is None and out.rent_fen == out.overdue_fen == out.damage_fen == 0
    assert out.deposit_refunded_fen == 5000
    assert await copy_status(copy.id) == "ON_SHELF"
    async with UnitOfWork() as s:
        detail = await service.get_copy(s, copy.id)
    assert detail.locations[0].to_at is None and detail.locations[0].location_type == "SHELF"


# ---------- S12b-AC-06（含 AC-02 欠款） ----------


async def test_return_overdue_missing_with_fees(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-06：租金 + 逾期费 + 赔偿 → 待付费用订单（欠款）；送修；异常关闭；付清后计入日报。"""
    _, w = world
    _, _, copy = await make_copy(w)
    _, _, other = await make_copy(w, "璀璨宝石")
    alice = await customer("alice")
    await settings(rent_fen_per_day=1000, overdue_fen_per_day=500)
    r = await rent(alice, copy.id)
    at(3 * DAY + timedelta(minutes=10))
    await sweep()
    await drain()
    at(5 * DAY - timedelta(hours=1))  # 逾期 1 天 23 小时 → 2 天；租了 4 天 23 小时 → 5 天
    async with UnitOfWork() as s:
        q = await rentals.quote(s, r.id)
    assert (q.rented_days, q.overdue_days, q.rent_fen, q.overdue_fen) == (5, 2, 5000, 1000)
    r = await get(r.id)
    out = await give_back(r, "MISSING", note="少了两张资源卡", damage=2000)
    assert out.status == "RETURNED" and out.rent_fen == 5000 and out.overdue_fen == 1000
    assert out.damage_fen == 2000 and out.fee_status == "OUTSTANDING" and out.fee_pay_code
    assert await copy_status(copy.id) == "MAINTENANCE"
    async with UnitOfWork() as s:
        rec = await s.scalar(select(MaintenanceRecord).where(MaintenanceRecord.copy_id == copy.id))
    assert rec is not None and "少了两张资源卡" in rec.description
    await drain()
    assert await overdue_case(r.id) == "RESOLVED"

    # 有欠款不能再租（S12b-AC-02）
    assert (await error(rent(alice, other.id))).code == "GAM_RENTAL_DEBT"

    assert out.fee_order_id is not None
    async with UnitOfWork() as s:
        fee_lines = (await txn_orders.get_order(s, out.fee_order_id)).lines
    assert [(x.description, x.desc_code, x.desc_params) for x in fee_lines] == [
        ("租金", "RENTAL_RENT", {}),
        ("逾期费", "RENTAL_OVERDUE_FEE", {}),
        ("损坏赔偿", "RENTAL_DAMAGE", {}),
    ]
    await pay_offline(out.fee_order_id, 8000)
    async with UnitOfWork() as s:
        rep = await reports.daily(s, date(2026, 12, 5), date(2026, 12, 12))
    assert sum(d.rental_fen for d in rep.days) == 8000
    assert sum(d.revenue_fen for d in rep.days) == 8000
    await rent(alice, other.id)  # 付清后可以再租


# ---------- S12b-AC-07 ----------


async def test_lost(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-07：登记丢失要 gam.catalog.manage、要原因；没收押金计入收入，库存退役，异常关闭。"""
    _, w = world
    _, _, copy = await make_copy(w)
    alice = await customer("alice")
    await settings(deposit_fen=10000)
    r = await rent(alice, copy.id)
    await pay_offline(await _deposit_order(r.id), 10000)
    await drain()
    at(3 * DAY + timedelta(minutes=10))
    await sweep()
    await drain()
    r = await get(r.id)
    async with UnitOfWork() as s:
        e = await error(
            rentals.lost(s, r.id, RentalLostIn(reason="联系不上", version=r.version), actor=CLERK)
        )
    assert e.code == "CORE_PERMISSION_DENIED"
    async with client(MANAGER) as c:
        resp = await c.post(
            f"/api/v1/gam/rentals/{r.id}/lost",
            json={"reason": "", "version": r.version},
            headers={"Idempotency-Key": "lost-1"},
        )
        assert resp.status_code in (400, 422)
        resp = await c.post(
            f"/api/v1/gam/rentals/{r.id}/lost",
            json={"reason": "顾客说弄丢了", "damage_fen": 3000, "version": r.version},
            headers={"Idempotency-Key": "lost-2"},
        )
        assert resp.status_code == 200, resp.text
    out = await get(r.id)
    assert out.status == "LOST" and out.deposit_forfeited and out.deposit_refunded_fen == 0
    assert out.fee_status == "OUTSTANDING" and out.damage_fen == 3000
    assert await copy_status(copy.id) == "RETIRED"
    await drain()
    assert await overdue_case(r.id) == "RESOLVED"
    async with UnitOfWork() as s:
        rep = await reports.daily(s, date(2026, 12, 5), date(2026, 12, 9))
    assert sum(d.deposit_forfeited_fen for d in rep.days) == 10000


# ---------- S12b-AC-08 ----------


async def test_mine_detail_permissions_and_race(world) -> None:  # type: ignore[no-untyped-def]
    """S12b-AC-08：我的租借只看到自己的；别人的详情 403；并发租同一盒只有一个成功。"""
    _, w = world
    _, _, c1 = await make_copy(w, "卡坦")
    _, _, c2 = await make_copy(w, "璀璨宝石")
    alice, bob = await customer("alice"), await customer("bob")
    ra = await rent(alice, c1.id)
    async with client(alice) as c:
        mine = (await c.get("/api/v1/gam/me/rentals")).json()
        assert [x["id"] for x in mine] == [str(ra.id)]
        assert (await c.get(f"/api/v1/gam/rentals/{ra.id}")).status_code == 200
        assert (await c.get("/api/v1/gam/rentals")).status_code == 403
    async with client(bob) as c:
        assert (await c.get("/api/v1/gam/me/rentals")).json() == []
        assert (await c.get(f"/api/v1/gam/rentals/{ra.id}")).status_code == 403
    async with client(CLERK) as c:
        rows = (await c.get("/api/v1/gam/rentals", params={"view": "open"})).json()
        assert [x["id"] for x in rows] == [str(ra.id)]
        detail = (await c.get(f"/api/v1/gam/rentals/{ra.id}")).json()
        assert detail["manifest"] == []

    codes = [await identity_code(alice), await identity_code(bob)]

    async def one(code: str) -> str:
        try:
            async with UnitOfWork() as s:
                await rentals.create(
                    s, RentalIn(copy_id=c2.id, identity_code=code, days=2), actor=CLERK
                )
            return "ok"
        except Exception as e:  # noqa: BLE001
            return getattr(e, "code", type(e).__name__)

    results = await asyncio.gather(*(one(c) for c in codes))
    assert sorted(results) == ["GAM_COPY_NOT_RENTABLE", "ok"]
