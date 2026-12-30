"""S50-AC-06：暂停消费后，关闭定时调度的应用仍应补处理已付款结账。"""

import asyncio

import pytest

from app.core.config import Settings
from app.core.db import UnitOfWork
from app.plt import runtime
from app.plt.service import events, scheduler, system
from app.ses import service as ses
from tests.ses.helpers import advance, register
from tests.ses.test_checkout import _cash, _session, _start
from tests.txn.helpers import setup_pricing
from tests.txn.test_refund_sweep import _events


async def test_dispatch_catches_up_without_scheduler(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime, "_dispatcher", None)
    monkeypatch.setattr(events, "_wake_callbacks", [])
    scheduled = asyncio.Event()

    async def record_scheduler(stop: asyncio.Event) -> None:
        scheduled.set()

    monkeypatch.setattr(scheduler, "run_forever", record_scheduler)
    tables = await setup_pricing()
    table = await register(tables.ids["T001"], 1)
    advance(60)
    checkout = await _start([table.seats[0].id])
    await _cash(checkout.order.id, checkout.order.total_fen)
    assert (await _session(table.id)).seats[0].status == "QUOTED"
    async with UnitOfWork() as s:
        backlog = (await system.status(s)).outbox
        assert backlog.pending > 0 and backlog.oldest_pending_at is not None
    assert await _events("ORDER_PAID") == 1

    for _ in range(2):
        worker = runtime.BackgroundRuntime(Settings(scheduler_enabled=False))
        await worker.start()
        try:
            async with asyncio.timeout(5):
                while True:
                    async with UnitOfWork() as s:
                        current = (await system.status(s)).outbox
                    if not current.pending:
                        break
                    await asyncio.sleep(0.02)
            assert not current.failed and not scheduled.is_set()
        finally:
            await worker.stop()
        async with UnitOfWork() as s:
            done = await ses.get_checkout(s, checkout.id)
        assert done.status == "COMPLETED" and done.seats[0].status == "CLOSED"
        assert (await _session(table.id)).status == "RELEASED"
        assert await _events("TABLE_RELEASED") == 1
