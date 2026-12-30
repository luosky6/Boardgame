"""S7a 预约：S7a-AC-01~11。

时钟冻结在 T0 = 上海 2026-12-05（周六）18:00；测试门店周五、周六 12:00~次日 02:00 营业。
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.gam import service as gam
from app.plt.dispatcher import Dispatcher
from app.rsv import hooks as _rsv_hooks  # noqa: F401 — 订阅与对 SES 的注册
from app.rsv.schemas import (
    CancelIn,
    ReservationIn,
    ReservationOut,
    ReservationUpdate,
    RsvSettings,
    StaffReservationIn,
)
from app.rsv.service import reservations as rsv
from app.ses import service as ses
from app.ses.schemas import RegisterIn
from app.txn import service as txn
from app.txn.models import Payment, SalesOrder
from app.txn.service import orders, pay, reports
from tests.gam.helpers import MANAGER as GAM_MANAGER
from tests.gam.helpers import title_in
from tests.mbr.helpers import pay_offline
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, customer, error, identity_code
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_refunds import do_refund

DAY = date(2026, 12, 5)


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def settings(**kw: int) -> None:
    async with UnitOfWork() as s:
        await rsv.put_settings(s, RsvSettings(**kw), actor=MANAGER)  # type: ignore[arg-type]


async def create(
    p: Principal, hours: float = 2, minutes: int = 180, party: int = 4, **kw
) -> ReservationOut:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await rsv.create(
            s,
            ReservationIn(
                start_at=clock.now() + timedelta(hours=hours),
                minutes=minutes,
                party_size=party,
                **kw,
            ),
            actor=p,
        )


async def staff_create(
    hours: float = 2, table: uuid.UUID | None = None, minutes: int = 180, **kw
) -> ReservationOut:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await rsv.staff_create(
            s,
            StaffReservationIn(
                start_at=clock.now() + timedelta(hours=hours),
                minutes=minutes,
                party_size=4,
                held_table_id=table,
                **kw,
            ),
            actor=CLERK,
        )


async def cancel(rid: uuid.UUID, p: Principal, reason: str | None = None) -> ReservationOut:
    async with UnitOfWork() as s:
        return await rsv.cancel(s, rid, CancelIn(reason=reason), actor=p)


async def get(rid: uuid.UUID) -> ReservationOut:
    async with UnitOfWork() as s:
        return await rsv.one_out(s, await rsv._load(s, rid))


async def register(table_id: uuid.UUID, rid: uuid.UUID | None = None, confirm: bool = False):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await ses.register_players(
            s,
            table_id,
            RegisterIn(count=2, reservation_id=rid, confirm_held=confirm),
            actor=CLERK,
        )


async def sweep() -> int:
    async with UnitOfWork() as s:
        return await rsv.sweep(s)


async def order(oid: uuid.UUID) -> SalesOrder:
    async with UnitOfWork() as s:
        return (await s.execute(select(SalesOrder).where(SalesOrder.id == oid))).scalar_one()


def at(minutes: int) -> None:
    clock.set_clock(clock.FrozenClock(T0 + timedelta(minutes=minutes)))


# ---------- S7a-AC-01 ----------


async def test_customer_create_and_limits():
    await setup_pricing()
    alice = await customer("alice")
    async with UnitOfWork() as s:
        title = await gam.create_title(s, title_in("卡坦"), actor=GAM_MANAGER)
    r = await create(alice, wish_title_ids=[title.id])
    assert r.status == "CONFIRMED" and r.deposit_order_id is None
    assert [t.name for t in r.wish_titles] == ["卡坦"] and r.minutes == 180

    assert (await error(create(alice, hours=24 * 15))).code == "RSV_TOO_FAR_AHEAD"
    assert (await error(create(alice, hours=-1))).code == "RSV_TIME_PAST"
    # 周六 18:00 + 7.5 小时 = 01:30 开始、04:30 结束，超过 02:00 打烊
    assert (await error(create(alice, hours=7.5))).code == "RSV_OUTSIDE_HOURS"
    # 周一不营业
    assert (await error(create(alice, hours=48))).code == "RSV_OUTSIDE_HOURS"
    assert (await error(create(alice, minutes=30))).code == "RSV_DURATION_INVALID"
    assert (await error(create(alice, party=21))).code == "RSV_PARTY_SIZE_INVALID"
    assert (await error(create(alice, wish_title_ids=[uuid.uuid4()]))).code == "RSV_WISH_INVALID"

    await create(alice, hours=3)
    await create(alice, hours=4)
    assert (await error(create(alice, hours=5))).code == "RSV_TOO_MANY"

    # 有欠款不能预约（AC-27）
    bob = await customer("bob")
    tables = list((await ses_tables()).values())
    async with UnitOfWork() as s:
        await txn.create_debt_orders(s, items=[item(tables[0], 60, bob.user_id)], actor=MANAGER)
    assert (await error(create(bob))).code == "RSV_DEBT_OUTSTANDING"


async def ses_tables() -> dict[str, uuid.UUID]:
    async with UnitOfWork() as s:
        from app.str import service as str_service

        return {t.code: t.id for t in await str_service.list_tables(s)}


# ---------- S7a-AC-02、03 ----------


async def test_staff_hold_and_board():
    await setup_pricing()
    t = await ses_tables()
    alice = await customer("alice")
    code = await identity_code(alice)
    r = await staff_create(hours=2, table=t["T001"], identity_code=code, note="靠窗")
    assert r.status == "CONFIRMED" and r.by_staff and r.held_table_code == "T001"
    assert r.user_id == alice.user_id and r.user_code
    # S45-AC-01：代建预约后会员码作废
    e = await error(staff_create(hours=2, identity_code=code))
    assert e.code == "IAM_IDENTITY_CODE_EXPIRED"
    # 同桌时段重叠
    assert (await error(staff_create(hours=4, table=t["T001"]))).code == "RSV_TABLE_TAKEN"
    # 不重叠（2+3=5 小时后开始）可以
    await staff_create(hours=5, table=t["T001"], minutes=60)

    async def held() -> dict[str, object]:
        async with UnitOfWork() as s:
            b = await ses.board(s)
        return {x.code: x.held for x in b.tables if x.held}

    assert await held() == {}  # 开始前 2 小时：还不在 60 分钟窗口内
    at(61)
    h = await held()
    assert list(h) == ["T001"] and h["T001"].reservation_id == r.id  # type: ignore[attr-defined]
    at(120 + 31)  # 开始后 31 分钟：窗口外
    assert await held() == {}


# ---------- S7a-AC-04、05 ----------


async def test_register_on_held_table():
    await setup_pricing()
    t = await ses_tables()
    r = await staff_create(hours=1, table=t["T001"])
    at(30)
    e = await error(register(t["T001"]))
    assert e.code == "SES_TABLE_HELD" and e.details["reservation_id"] == str(r.id)
    assert "19:00" in e.message
    assert e.message == f"此桌 19:00 已预定（{e.details['party_size']} 人），确定继续登记？"
    assert e.details["at"] == "19:00"
    # 带确认照常登记，预约不变
    await register(t["T001"], confirm=True)
    assert (await get(r.id)).status == "CONFIRMED"
    # 客人到了，换到 T002 并关联预约
    out = await register(t["T002"], rid=r.id)
    got = await get(r.id)
    assert got.status == "ARRIVED"
    async with UnitOfWork() as s:
        row = await rsv._load(s, r.id)
        assert row.arrived_table_session_id == out.id
    # 重复关联
    assert (await error(register(t["T002"], rid=r.id))).code == "RSV_NOT_ARRIVABLE"


async def test_link_cancelled_and_held_by_itself():
    await setup_pricing()
    t = await ses_tables()
    a = await staff_create(hours=1, table=t["T001"])
    b = await staff_create(hours=1, table=t["T002"])
    await cancel(b.id, CLERK, "客人改期")
    at(30)
    assert (await error(register(t["T002"], rid=b.id))).code == "RSV_NOT_ARRIVABLE"
    # 关联的正是预留这张桌的预约：不用确认
    await register(t["T001"], rid=a.id)
    assert (await get(a.id)).status == "ARRIVED"


# ---------- S7a-AC-06 ----------


async def test_no_show_releases_hold():
    await setup_pricing()
    t = await ses_tables()
    r = await staff_create(hours=1, table=t["T001"])
    at(60 + 29)
    assert await sweep() == 0
    at(60 + 30)
    assert await sweep() == 1
    got = await get(r.id)
    assert got.status == "NO_SHOW"
    async with UnitOfWork() as s:
        b = await ses.board(s)
    assert all(x.held is None for x in b.tables)


# ---------- S7a-AC-07~09 押金 ----------


async def _deposit_paid(p: Principal, hours: float = 5) -> ReservationOut:
    r = await create(p, hours=hours)
    assert r.status == "PENDING" and r.deposit_pay_code and r.deposit_fen == 5000
    await pay_offline(r.deposit_order_id, 5000)  # type: ignore[arg-type]
    await drain()
    got = await get(r.id)
    assert got.status == "CONFIRMED" and got.deposit_status == "PAID"
    return got


async def test_deposit_flow_and_refund_rules():
    await setup_pricing()
    await settings(deposit_fen=5000, max_active_per_user=10)
    alice = await customer("alice")

    # 提前取消（开始前 5 小时 > 2 小时）：全退
    r = await _deposit_paid(alice)
    out = await cancel(r.id, alice)
    assert out.status == "CANCELLED" and out.deposit_refunded_fen == 5000
    assert not out.deposit_forfeited

    # 临近取消（开始前 1 小时）：不退，没收
    r = await _deposit_paid(alice, hours=1)
    out = await cancel(r.id, alice)
    assert out.deposit_refunded_fen == 0 and out.deposit_forfeited

    # 店员取消：一律全退
    r = await _deposit_paid(alice, hours=1)
    out = await cancel(r.id, CLERK, "店里临时有事")
    assert out.deposit_refunded_fen == 5000 and out.cancelled_by == "STAFF"

    # 到店：全退
    r = await _deposit_paid(alice, hours=1)
    t = await ses_tables()
    await register(t["T001"], rid=r.id)
    await drain()
    got = await get(r.id)
    assert got.status == "ARRIVED" and got.deposit_refunded_fen == 5000

    # 爽约：不退
    r = await _deposit_paid(alice, hours=1)
    at(60 + 30)
    await sweep()
    got = await get(r.id)
    assert got.status == "NO_SHOW" and got.deposit_forfeited and got.deposit_refunded_fen == 0


async def test_deposit_unpaid_expires_and_late_payment_refunds():
    await setup_pricing()
    await settings(deposit_fen=5000)
    alice = await customer("alice")
    r = await create(alice, hours=5)
    # 未付时取消：订单作废
    out = await cancel(r.id, alice)
    assert out.deposit_status == "VOIDED" and out.deposit_refunded_fen == 0

    # 报价过期未付 → 定时任务取消
    r = await create(alice, hours=5)
    at(60 * 3)
    assert await sweep() == 1
    got = await get(r.id)
    assert got.status == "CANCELLED" and got.cancelled_by == "SYSTEM"
    assert got.deposit_status == "VOIDED"

    # 取消后才付清（例如作废前已在付款）：自动全退
    clock.set_clock(clock.FrozenClock(T0))
    r = await create(alice, hours=5)
    async with UnitOfWork() as s:
        row = await rsv._load(s, r.id, lock=True)
        row.status = "CANCELLED"  # 模拟：预约先被取消，押金订单仍待付
    await pay_offline(r.deposit_order_id, 5000)  # type: ignore[arg-type]
    await drain()
    got = await get(r.id)
    assert got.status == "CANCELLED" and got.deposit_refunded_fen == 5000


async def test_deposit_abandoned_payment_released():
    """S28a-AC-06：顾客发起押金支付后离开；支付超时关闭后，预约清扫能作废押金、取消预约。"""
    await setup_pricing()
    await settings(deposit_fen=5000)
    alice = await customer("alice")
    r = await create(alice, hours=5)
    async with UnitOfWork() as s:
        await pay.initiate(s, r.deposit_pay_code, user=alice)  # type: ignore[arg-type]
    at(60 * 3)
    assert await sweep() == 0  # 支付还没关闭，押金订单动不了
    async with UnitOfWork() as s:
        assert await pay.sweep_overdue(s) == 1
    assert await sweep() == 1
    got = await get(r.id)
    assert (got.status, got.deposit_status) == ("CANCELLED", "VOIDED")


# ---------- S7a-AC-10 ----------


async def test_permissions():
    await setup_pricing()
    t = await ses_tables()
    alice = await customer("alice")
    bob = await customer("bob")
    r = await create(alice)
    async with UnitOfWork() as s:
        e = await error(
            rsv.update(s, r.id, ReservationUpdate(version=r.version, party_size=2), actor=bob)
        )
    assert e.code == "RSV_NOT_OWNER"
    assert (await error(cancel(r.id, bob))).code == "RSV_NOT_OWNER"
    async with UnitOfWork() as s:
        e = await error(
            rsv.update(
                s, r.id, ReservationUpdate(version=r.version, held_table_id=t["T001"]), actor=alice
            )
        )
    assert e.code == "RSV_STAFF_ONLY_FIELD"
    # 本人改人数、时间
    async with UnitOfWork() as s:
        out = await rsv.update(
            s,
            r.id,
            ReservationUpdate(version=r.version, party_size=2, minutes=120),
            actor=alice,
        )
    assert out.party_size == 2 and out.minutes == 120
    # 店员指定桌位；旧版本号冲突
    async with UnitOfWork() as s:
        out = await rsv.update(
            s, r.id, ReservationUpdate(version=out.version, held_table_id=t["T001"]), actor=CLERK
        )
    assert out.held_table_code == "T001"
    async with UnitOfWork() as s:
        e = await error(
            rsv.update(s, r.id, ReservationUpdate(version=1, party_size=3), actor=CLERK)
        )
    assert e.code == "CORE_VERSION_CONFLICT"
    # 店员取消要原因
    assert (await error(cancel(r.id, CLERK))).code == "RSV_REASON_REQUIRED"

    # HTTP：顾客不能代建、不能看某天列表、不能改设置
    async with client(alice) as c:
        r1 = await c.post(
            "/api/v1/rsv/staff/reservations",
            json={
                "start_at": (T0 + timedelta(hours=2)).isoformat(),
                "minutes": 120,
                "party_size": 2,
            },
            headers={"Idempotency-Key": "k1"},
        )
        assert r1.status_code == 403
        assert (await c.get("/api/v1/rsv/reservations")).status_code == 403
        r2 = await c.put("/api/v1/rsv/settings", json={}, headers={"Idempotency-Key": "k2"})
        assert r2.status_code == 403
        mine = (await c.get("/api/v1/rsv/me/reservations")).json()
        assert [x["id"] for x in mine] == [str(r.id)]
        # 顾客创建时不能带桌位字段
        r3 = await c.post(
            "/api/v1/rsv/reservations",
            json={
                "start_at": (T0 + timedelta(hours=3)).isoformat(),
                "minutes": 120,
                "party_size": 2,
                "held_table_id": str(t["T001"]),
            },
            headers={"Idempotency-Key": "k3"},
        )
        assert r3.status_code == 422
    async with client(CLERK) as c:
        rows = (await c.get("/api/v1/rsv/reservations", params={"day": "2026-12-05"})).json()
        assert [x["id"] for x in rows] == [str(r.id)]
        assert [x["id"] for x in (await c.get("/api/v1/rsv/arrivals")).json()["reservations"]] == [
            str(r.id)
        ]


# ---------- S7a-AC-11 ----------


async def test_daily_report_deposit_forfeited():
    await setup_pricing()
    await settings(deposit_fen=5000, max_active_per_user=10)
    alice = await customer("alice")
    kept = await _deposit_paid(alice, hours=1)  # 之后爽约 → 没收
    back = await _deposit_paid(alice, hours=5)  # 提前取消 → 退还
    await cancel(back.id, alice)
    at(60 + 30)
    await sweep()
    async with UnitOfWork() as s:
        rep = await reports.daily(s, DAY, DAY)
    day = rep.days[0]
    assert day.deposit_forfeited_fen == 5000
    assert day.revenue_fen == 5000  # 只有没收的押金是收入
    assert day.collected == {"CASH": 5000}  # 收 10000，退 5000
    assert kept.deposit_order_id is not None
    assert (await order(kept.deposit_order_id)).forfeited_at is not None


async def test_forfeited_deposit_ignores_overpayment():
    """S51-AC-05：押金付了两次后没收，收入只算一份；退掉多收的一份后不变。"""
    await setup_pricing()
    await settings(deposit_fen=5000, max_active_per_user=10)
    alice = await customer("alice")
    oid = (await _deposit_paid(alice, hours=1)).deposit_order_id
    assert oid is not None
    async with UnitOfWork() as s:  # 原线上付款迟到
        o = await orders.load_order(s, oid, lock=True)
        now = clock.now()
        extra = Payment(
            id=new_id(),
            store_id=o.store_id,
            order_id=oid,
            channel="CASH",
            amount_fen=5000,
            status="CONFIRMED",
            created_at=now,
            confirmed_at=now,
        )
        s.add(extra)
        await s.flush()
        await orders.apply_payment(s, o, extra, actor=MANAGER)
    at(60 + 30)
    await sweep()
    for refund in (False, True):
        if refund:
            await do_refund(oid, extra.id, 5000)
        async with UnitOfWork() as s:
            day = (await reports.daily(s, DAY, DAY)).days[0]
        assert (day.deposit_forfeited_fen, day.revenue_fen) == (5000, 5000)
