"""S47-AC-05：订单能翻到最后，同一时刻的订单不漏、不重复。"""

import uuid
from datetime import timedelta

from app.core import clock
from app.core.db import UnitOfWork
from app.txn.models import SalesOrder
from app.txn.service import orders
from tests.mbr.helpers import quote
from tests.plt.helpers import client
from tests.ses.helpers import error
from tests.txn.helpers import item, setup_pricing
from tests.txn.test_finance import FINANCE

TOTAL = 205


async def _many() -> list[uuid.UUID]:
    """205 张订单，每 30 张同一时刻（页尾落在同一时刻中间），一半作废。"""
    t = await setup_pricing()
    first = await quote(item(t.ids["T001"], 60))
    async with UnitOfWork() as s:
        base = await s.get(SalesOrder, first.id)
        assert base is not None
        skip = {"id", "code", "pay_code", "created_at", "status"}
        same = {
            c.key: getattr(base, c.key) for c in SalesOrder.__table__.columns if c.key not in skip
        }
        now = clock.now()
        for i in range(1, TOTAL):
            s.add(
                SalesOrder(
                    id=uuid.uuid4(),
                    code=f"TEST-{i:04d}",
                    pay_code=f"test-pay-{i:04d}",
                    created_at=now - timedelta(minutes=i // 30),
                    status="VOIDED" if i % 2 else "QUOTED",
                    **same,
                )
            )
    async with UnitOfWork() as s:
        return [o.id for o in await orders.list_orders(s, limit=1000)]


async def _walk(**query: str) -> list[str]:
    seen: list[str] = []
    async with client(FINANCE) as c:
        while True:
            params = {**query, "limit": "100", **({"before_id": seen[-1]} if seen else {})}
            r = await c.get("/api/v1/txn/orders", params=params)
            assert r.status_code == 200, r.text
            page = [o["id"] for o in r.json()]
            seen += page
            if len(page) < 100:
                return seen


async def test_pages_cover_every_order():
    every = [str(i) for i in await _many()]
    assert len(every) == TOTAL
    got = await _walk()
    assert got == every
    void, quoted = await _walk(status="VOIDED"), await _walk(status="QUOTED")
    assert len(void) == 102 and set(void) | set(quoted) == set(every)
    assert not set(void) & set(quoted)


async def test_unknown_cursor():
    await setup_pricing()
    async with UnitOfWork() as s:
        e = await error(orders.list_orders(s, before_id=uuid.uuid4()))
    assert e.code == "TXN_ORDER_NOT_FOUND"
