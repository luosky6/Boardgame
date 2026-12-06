"""S10a 自动优惠：S10a-AC-01~04、06、07（后台部分）。

T0 = 2026-12-05 周六 18:00（上海），HOLIDAY，每小时 1200、封顶 6000、起步 60 分钟。
"""

from datetime import date
from typing import Any

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.str import service as str_service
from app.txn.schemas import PromotionIn, PromotionUpdate
from app.txn.service import promotions, reports
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import advance, customer, identity_code, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import MANAGER, setup_pricing

DAY = date(2026, 12, 5)


async def _type_id() -> str:
    async with UnitOfWork() as s:
        return str((await str_service.list_table_types(s))[0].id)


async def _promo(kind: str, name: str = "活动", stackable: bool = False, **config: Any):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await promotions.create_promotion(
            s,
            PromotionIn(kind=kind, name=name, stackable=stackable, config=config),  # type: ignore[arg-type]
            actor=MANAGER,
        )


def _key(k: str) -> dict[str, str]:
    return {"Idempotency-Key": k}


def _kinds(order: Any) -> list[tuple[str, int]]:
    return [(x.kind, x.amount_fen) for x in order.lines]


async def test_time_discount_and_package():
    """AC-01、02：符合条件才打折；套餐超出部分按原价；停用后不打。"""
    t = await setup_pricing()
    tid = await _type_id()
    td = await _promo(
        "TIME_DISCOUNT", "周末八折", pay_pct=80, weekdays=[6, 7], table_type_ids=[tid]
    )
    await _promo("TIME_DISCOUNT", "工作日五折", pay_pct=50, weekdays=[1, 2, 3, 4, 5])
    await _promo("TIME_DISCOUNT", "别的桌型", pay_pct=10, table_type_ids=["other"])
    s1 = await register(t.ids["T001"], 1)
    advance(120)  # 2 小时 = 2400
    co = await _start([s1.seats[0].id])
    assert _kinds(co.order)[:2] == [("SEAT_TIME", 2400), ("PROMOTION", -480)]
    line = co.order.lines[1]
    assert line.snapshot["promotion_id"] == str(td.id) and line.snapshot["version"] == 1
    assert co.order.total_fen == 1920

    # 修改优惠后已有报价不变；停用后新报价不打折
    async with UnitOfWork() as s:
        await promotions.update_promotion(
            s,
            td.id,
            PromotionUpdate(
                kind="TIME_DISCOUNT",
                name="周末八折",
                active=False,
                config=td.config,
                version=td.version,
            ),
            actor=MANAGER,
        )
    s2 = await register(t.ids["T002"], 1)
    advance(60)
    co2 = await _start([s2.seats[0].id])
    assert co2.order.total_fen == 1200 and [k for k, _ in _kinds(co2.order)] == ["SEAT_TIME"]

    # 套餐：3 小时 30 元；玩 4 小时 = 3000 + 1200 < 4800
    await _promo("PACKAGE", "欢乐三小时", hours=3, price_fen=3000)
    s3 = await register(t.ids["T002"], 2)
    new = [x for x in s3.seats if x.id != s2.seats[0].id]
    advance(240)
    co3 = await _start([new[0].id])
    assert _kinds(co3.order) == [("SEAT_TIME", 4800), ("PROMOTION", -600)]


async def test_new_customer_first_order_only():
    """AC-03：绑定用户的第一单享受，付清后不再享受；作废的报价不算；未绑定的不享受。"""
    t = await setup_pricing()
    await _promo("NEW_CUSTOMER", "新客立减", mode="AMOUNT", off_fen=500)
    u = await customer("新人")
    s1 = await register(t.ids["T001"], 2, [await identity_code(u)])
    bound = next(x for x in s1.seats if x.user_id is not None)
    guest = next(x for x in s1.seats if x.user_id is None)
    advance(60)
    co = await _start([bound.id, guest.id])
    kinds = _kinds(co.order)
    assert kinds.count(("PROMOTION", -500)) == 1 and co.order.total_fen == 2400 - 500
    assert co.order.lines[0].snapshot["user_id"] in (str(u.user_id), None)
    await _cash(co.order.id, co.order.total_fen)
    await drain()

    s2 = await register(t.ids["T002"], 1, [await identity_code(u)])
    advance(60)
    co2 = await _start([s2.seats[0].id])
    assert co2.order.total_fen == 1200


async def test_exclusive_vs_stack_and_report():
    """AC-04、06：默认取最便宜的一项；都可叠加时按顺序、每步四舍五入；日报"促销与优惠券"列。"""
    t = await setup_pricing()
    await _promo("TIME_DISCOUNT", "九折", pay_pct=90)
    await _promo("NEW_CUSTOMER", "新客七折", pay_pct=70)
    u = await customer("新人")
    s1 = await register(t.ids["T001"], 1, [await identity_code(u)])
    advance(100)  # 2000
    co = await _start([s1.seats[0].id])
    # 互斥：新客七折（600）比九折（200）大
    assert _kinds(co.order) == [("SEAT_TIME", 2000), ("PROMOTION", -600)]

    # 改成都可叠加：先九折 200，再新客 600 × 1800 / 2000 = 540
    async with UnitOfWork() as s:
        for p in await promotions.list_promotions(s):
            await promotions.update_promotion(
                s,
                p.id,
                PromotionUpdate(
                    kind=p.kind,  # type: ignore[arg-type]
                    name=p.name,
                    stackable=True,
                    config=p.config,
                    version=p.version,
                ),
                actor=MANAGER,
            )
    s2 = await register(t.ids["T002"], 1, [await identity_code(await customer("另一个"))])
    advance(100)
    co2 = await _start([s2.seats[0].id])
    assert _kinds(co2.order)[1:] == [("PROMOTION", -200), ("PROMOTION", -540)]
    assert [x.snapshot["version"] for x in co2.order.lines[1:]] == [2, 2]
    await _cash(co2.order.id, co2.order.total_fen)
    async with UnitOfWork() as s:
        rep = await reports.daily(s, DAY, DAY)
    assert rep.total.promotion_discount_fen == -740


async def test_admin_permissions_and_audit():
    """AC-07（后台）：无权限 403；配置不正确 400；写审计。"""
    await setup_pricing()
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    body = {"kind": "TIME_DISCOUNT", "name": "八折", "config": {"pay_pct": 80}}
    async with client(staff) as c:
        assert (await c.get("/api/v1/txn/admin/promotions")).status_code == 403
    async with client(mgr) as c:
        r = await c.post("/api/v1/txn/admin/promotions", json=body, headers=_key("a"))
        assert r.status_code == 201, r.text
        bad = {**body, "config": {"mode": "SPECIAL"}}
        r = await c.post("/api/v1/txn/admin/promotions", json=bad, headers=_key("b"))
        assert r.status_code == 400
        bad = {**body, "kind": "PACKAGE", "config": {"hours": 0, "price_fen": 1}}
        r = await c.post("/api/v1/txn/admin/promotions", json=bad, headers=_key("c"))
        assert r.status_code == 400
        assert len((await c.get("/api/v1/txn/admin/promotions")).json()) == 1
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog).where(AuditLog.action == "txn.promotion.create"))
