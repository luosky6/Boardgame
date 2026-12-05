"""S5d 对账、收入日报与顾客账单（S5d-AC-01~13）。"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.str import service as store
from app.txn.schemas import ReconIn, ReconRowIn
from app.txn.service import finance, orders, pay, recon, reports, sales
from app.txn.service.reports import amortize
from tests.mbr.helpers import buy, cfg, make_product, pay_offline, quote, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import customer, error
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback
from tests.txn.test_refunds import do_refund, redeem, voucher_type

FINANCE = Principal(
    actor_type="USER",
    actor_id="finance",
    staff_id=uuid.uuid4(),
    role_code="finance",
    permissions=frozenset({"txn.finance.view"}),
)


async def today() -> date:
    async with UnitOfWork() as s:
        return await store.business_day(s)


async def reconcile(day: date, channel: str, rows=(), counted=None, platform=None):  # type: ignore[no-untyped-def]
    data = ReconIn(
        channel=channel,
        platform=platform,
        business_day=day,
        rows=[ReconRowIn(kind=k, ref=r, amount_fen=a) for k, r, a in rows],
        counted_fen=counted,
    )
    async with UnitOfWork() as s:
        return await recon.create(s, data, actor=MANAGER)


async def report(first: date, last: date | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await reports.daily(s, first, last or first)


async def wechat_paid(order_id: uuid.UUID, user: Principal, amount: int) -> uuid.UUID:
    async with UnitOfWork() as s:
        code = (await orders.get_order(s, order_id)).pay_code
        init = await pay.initiate(s, code, user=user)
    assert await _callback(init.payment_id, amount)
    return init.payment_id


def results(batch) -> list[tuple[str, str]]:  # type: ignore[no-untyped-def]
    return [(x.kind, x.result) for x in batch.items]


async def test_wechat_reconciliation():
    """S5d-AC-01、02：一致、金额不一致、只在对方；漏掉的退款只在系统。"""
    t = await setup_pricing()
    alice = await customer("alice")
    o1, o2 = await quote(item(t.ids["T001"], 300)), await quote(item(t.ids["T001"], 100))
    p1 = await wechat_paid(o1.id, alice, 6000)
    p2 = await wechat_paid(o2.id, alice, 2000)
    r1 = (await do_refund(o1.id, p1, 1000)).refunds[0].id
    day = await today()
    rows = [("PAY", str(p1), 6000), ("PAY", str(p2), 2500), ("REFUND", str(r1), 1000)]
    b = await reconcile(day, "WECHAT", rows + [("PAY", "X999", 500)])
    assert results(b) == [
        ("PAY", "MATCHED"),
        ("PAY", "AMOUNT_MISMATCH"),
        ("REFUND", "MATCHED"),
        ("PAY", "ONLY_EXTERNAL"),
    ]
    assert (b.status, b.internal_fen, b.external_fen) == ("HAS_DIFF", 7000, 8000)
    assert b.items[0].order_code == o1.code
    b2 = await reconcile(day, "WECHAT", rows[:2])
    assert results(b2)[2] == ("REFUND", "ONLY_INTERNAL")
    dup = await error(reconcile(day, "WECHAT", [rows[0], rows[0]]))
    assert dup.code == "TXN_RECON_DUPLICATE_REF"
    assert (
        await error(reconcile(day + timedelta(days=1), "WECHAT"))
    ).code == "TXN_RECON_FUTURE_DAY"


async def test_voucher_reconciliation():
    """S5d-AC-03：按结算价比对；已撤销的券不算系统侧。"""
    t = await setup_pricing()
    a = await voucher_type(kind="FIXED_AMOUNT", face_fen=5000, settle_price_fen=4200)
    b = await voucher_type(kind="FIXED_AMOUNT", face_fen=2000, settle_price_fen=2800)
    await redeem((await quote(item(t.ids["T001"], 300))).id, a, "AAAA1")
    q2 = await redeem((await quote(item(t.ids["T001"], 100))).id, b, "BBBB2")
    await do_refund(q2.id, q2.payments[0].id, 2000)
    batch = await reconcile(
        await today(),
        "VOUCHER",
        [("VOUCHER", "aaaa1", 4200), ("VOUCHER", "BBBB2", 2800)],
        platform="MEITUAN",
    )
    assert results(batch) == [("VOUCHER", "MATCHED"), ("VOUCHER", "ONLY_EXTERNAL")]


async def test_cash_count_and_resolve():
    """S5d-AC-04：现金收 60、退 12，清点 46 → 不一致；处理后"已处理"，有审计；不能重复处理。"""
    t = await setup_pricing()
    o = await quote(item(t.ids["T001"], 300))
    paid = await pay_offline(o.id, 6000)
    await do_refund(o.id, paid.payments[0].id, 1200)
    b = await reconcile(await today(), "CASH", counted=4600)
    assert results(b) == [("TOTAL", "AMOUNT_MISMATCH")]
    assert (b.internal_fen, b.external_fen) == (4800, 4600)
    async with UnitOfWork() as s:
        out = await recon.resolve_item(s, b.items[0].id, "少找零 2 元", actor=MANAGER)
    assert out.status == "RESOLVED" and out.items[0].resolution_note == "少找零 2 元"
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "txn.reconcile.resolve"))
    async with UnitOfWork() as s:
        again = await error(recon.resolve_item(s, b.items[0].id, "x", actor=MANAGER))
    assert again.code == "TXN_RECON_ITEM_RESOLVED"
    ok = await reconcile(await today(), "CASH", counted=4800)
    assert ok.status == "BALANCED"


async def test_permissions():
    """S5d-AC-13：只有 txn.finance.view 的能看不能建；没有的 403。"""
    await setup_pricing()
    day = (await today()).isoformat()
    body = {"channel": "CASH", "business_day": day, "counted_fen": 0}
    async with client(FINANCE) as c:
        assert (await c.get("/api/v1/txn/reconciliations")).status_code == 200
        assert (await c.get(f"/api/v1/txn/reports/daily?from={day}&to={day}")).status_code == 200
        r = await c.post("/api/v1/txn/reconciliations", json=body, headers={"Idempotency-Key": "a"})
        assert r.status_code == 403
    async with client(MANAGER) as c:
        r = await c.post("/api/v1/txn/reconciliations", json=body, headers={"Idempotency-Key": "a"})
        assert r.status_code == 201 and r.json()["status"] == "BALANCED"
        assert (await c.get("/api/v1/txn/payments")).status_code == 200
        assert (await c.get("/api/v1/txn/refunds")).status_code == 200
    async with client(Principal(actor_type="USER", actor_id="x", user_id=uuid.uuid4())) as c:
        assert (await c.get("/api/v1/txn/payments")).status_code == 403


async def test_wallet_bonus_is_discount():
    """S5d-AC-05、09：储值付 60（本金 45、赠送 15）→ 收入 45；充值不算收入。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 10000}])
    await topup(alice, 30000)
    day = await today()
    assert (await report(day)).days[0].revenue_fen == 0
    o = await quote(item(t.ids["T001"], 300))
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)
    rep = (await report(day)).days[0]
    assert (rep.seat_time_fen, rep.wallet_bonus_fen, rep.revenue_fen) == (6000, -1500, 4500)
    assert rep.collected == {"CASH": 30000, "WALLET": 6000}
    assert (rep.topup_principal_fen, rep.topup_bonus_fen) == (30000, 10000)
    assert (rep.wallet_spend_principal_fen, rep.wallet_spend_bonus_fen) == (4500, 1500)


async def test_voucher_settle_price_is_revenue():
    """S5d-AC-06：50 元券（结算 42）付清 50 元的订单 → 收入 42。"""
    t = await setup_pricing()
    vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=5000, settle_price_fen=4200)
    await redeem((await quote(item(t.ids["T001"], 250))).id, vt, "V0001")
    rep = (await report(await today())).days[0]
    assert (rep.seat_time_fen, rep.voucher_diff_fen, rep.revenue_fen) == (5000, -800, 4200)
    assert rep.collected == {"VOUCHER": 5000}


async def test_membership_amortized_and_refund():
    """S5d-AC-07、08：30 天卡 9000 每天摊 300；第 11 天退 6000 → 当天 0，合计 3000。"""
    await setup_pricing()
    alice = await customer("alice")
    p = await make_product("M30", cfg(holiday="FREE"), price=9000)
    o = await buy(alice, p.id)
    d0 = await today()
    out = await report(d0, d0 + timedelta(days=29))
    assert [d.membership_fen for d in out.days] == [300] * 30
    assert out.total.revenue_fen == 9000 and out.days[0].membership_sales_fen == 9000
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=10)))
    await do_refund(o.id, o.payments[0].id, 6000)
    out = await report(d0, d0 + timedelta(days=29))
    assert [d.membership_fen for d in out.days] == [300] * 10 + [0] * 20
    assert out.total.membership_fen == 3000
    assert out.days[10].membership_sales_fen == -6000


async def test_debt_recognized_once():
    """S5d-AC-10：欠款当天确认收入，次日补缴只算收款。"""
    t = await setup_pricing()
    async with UnitOfWork() as s:
        debt = (
            await orders.create_debt_orders(
                s, items=[item(t.ids["T001"], 100, uuid.uuid4())], actor=MANAGER
            )
        )[0]
    d0 = await today()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=1)))
    await pay_offline(debt.id, 2000)
    out = await report(d0, d0 + timedelta(days=1))
    first, second = out.days
    assert (first.seat_time_fen, first.debt_new_fen, first.revenue_fen) == (2000, 2000, 2000)
    assert (second.debt_repaid_fen, second.revenue_fen, second.collected) == (
        2000,
        0,
        {"CASH": 2000},
    )
    assert out.debt_outstanding_fen == 0


async def test_refund_reduces_revenue():
    """S5d-AC-11：现金付清 60 后退 6 → 收入 54，收款·现金 54。"""
    t = await setup_pricing()
    o = await quote(item(t.ids["T001"], 300))
    paid = await pay_offline(o.id, 6000)
    await do_refund(o.id, paid.payments[0].id, 600)
    rep = (await report(await today())).days[0]
    assert (rep.refund_fen, rep.revenue_fen, rep.collected) == (-600, 5400, {"CASH": 5400})
    day = await today()
    assert (await error(report(day, day + timedelta(days=62)))).code == "TXN_REPORT_RANGE"


def test_amortize_edges():
    d = date(2026, 1, 1)
    assert list(amortize(1000, d, d + timedelta(days=2), []).values()) == [334, 333, 333]
    assert amortize(9000, d + timedelta(days=5), d + timedelta(days=34), [(d, 9000)]) == {d: 0}
    late = amortize(300, d, d + timedelta(days=2), [(d + timedelta(days=10), 100)])
    assert late[d + timedelta(days=10)] == -100 and sum(late.values()) == 200


async def test_my_bills():
    """S5d-AC-12：只看到付款人是自己的订单；别人的 404。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    p = await make_product("M30", cfg(holiday="FREE"), price=9000)
    await buy(alice, p.id)
    other = await buy(bob, p.id)
    o = await quote(item(t.ids["T001"], 100))  # 店员结账，alice 微信付
    await wechat_paid(o.id, alice, 2000)
    async with UnitOfWork() as s:
        mine = await finance.my_orders(s, alice.user_id, before=None, limit=20)
        assert {x.id for x in mine} == {o.id} | {
            x.id for x in mine if x.source_type == "MEMBERSHIP"
        }
        assert len(mine) == 2
        assert (await finance.my_order(s, alice.user_id, o.id)).paid_fen == 2000
    async with UnitOfWork() as s:
        assert (
            await error(finance.my_order(s, alice.user_id, other.id))
        ).code == "TXN_ORDER_NOT_FOUND"
