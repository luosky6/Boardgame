"""S52：财务的订单列表只看多收待退的；支付结果带订单号和渠道。"""

import itertools
import uuid

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.txn import models as m
from app.txn.models import SalesOrder
from app.txn.service import orders, pay
from tests.mbr.helpers import quote
from tests.plt.helpers import client
from tests.ses.helpers import customer
from tests.txn.helpers import item, setup_pricing
from tests.txn.test_finance import FINANCE

SOURCES = (m.SRC_CHECKOUT, m.SRC_RENTAL_FEE, m.SRC_TOPUP, m.SRC_DEPOSIT)
STATUSES = (m.QUOTED, m.OUTSTANDING, m.PAID, m.VOIDED)
# 应收 1000：已付、已退、其中退多收的
MONEY = ((1500, 0, 0), (1500, 200, 200), (1500, 500, 500), (1500, 1500, 1500), (800, 0, 0))


async def test_filter_matches_pending_amount():
    """S52-AC-04：每种来源、状态和退款进度，筛选结果都和待退金额一致。"""
    t = await setup_pricing()
    first = await quote(item(t.ids["T001"], 60))
    async with UnitOfWork() as s:
        base = await s.get(SalesOrder, first.id)
        assert base is not None
        own = {"id", "code", "pay_code", "source_type", "source_id", "status", "overpaid"}
        own |= {"total_fen", "subtotal_fen", "adjust_fen", "paid_fen", "refunded_fen"}
        own |= {"overpaid_refunded_fen"}
        same = {c.key: getattr(base, c.key) for c in SalesOrder.__table__.columns}
        same = {k: v for k, v in same.items() if k not in own}
        cases = itertools.product(SOURCES, STATUSES, MONEY, (True, False))
        for n, (source, status, (paid, refunded, excess), overpaid) in enumerate(cases):
            s.add(
                SalesOrder(
                    id=uuid.uuid4(),
                    code=f"TEST-{n:04d}",
                    pay_code=f"test-pay-{n:04d}",
                    source_type=source,
                    source_id=uuid.uuid4(),
                    status=status,
                    overpaid=overpaid,
                    total_fen=1000,
                    subtotal_fen=1000,
                    adjust_fen=0,
                    paid_fen=paid,
                    refunded_fen=refunded,
                    overpaid_refunded_fen=excess,
                    **same,
                )
            )
    async with UnitOfWork() as s:
        every = await orders.list_orders(s, limit=1000)
    want = {str(o.id): o.overpayment_pending_fen for o in every if o.overpayment_pending_fen > 0}
    assert 0 < len(want) < len(every)
    async with client(FINANCE) as c:
        r = await c.get("/api/v1/txn/orders", params={"overpay_pending": "true", "limit": "200"})
    assert r.status_code == 200, r.text
    assert {o["id"]: o["overpayment_pending_fen"] for o in r.json()} == want


async def test_filter_needs_finance():
    """S52-AC-04：没有财务权限不能看。"""
    async with client(Principal(actor_type="USER", actor_id="x", user_id=uuid.uuid4())) as c:
        r = await c.get("/api/v1/txn/orders", params={"overpay_pending": "true"})
    assert r.status_code == 403


async def test_payment_result_names_order_and_channel():
    """S52-AC-06：付款人能看到订单号和支付方式，别人查不到。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    order = await quote(item(t.ids["T001"], 60))
    async with UnitOfWork() as s:
        p = await pay.initiate(s, order.pay_code, user=alice)
    async with client(alice) as c:
        r = await c.get(f"/api/v1/txn/payments/{p.payment_id}")
    assert (r.json()["order_code"], r.json()["channel"]) == (order.code, "WECHAT")
    async with client(bob) as c:
        assert (await c.get(f"/api/v1/txn/payments/{p.payment_id}")).status_code == 404
