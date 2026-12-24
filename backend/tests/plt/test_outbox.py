"""S1-AC-03：outbox 事件在提交后投递，回滚不投递，订阅者只处理一次，失败重试。"""

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.plt.dispatcher import FAILED, Dispatcher, replay
from app.plt.models import Outbox
from app.plt.service import events
from tests.plt.helpers import count

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class Recorder:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_values: set[str] = set()

    async def handle(self, session, event: events.Event) -> None:
        value = event.payload["value"]
        if value in self.fail_values:
            raise RuntimeError(f"fail {value}")
        self.calls.append(value)


@pytest.fixture
async def subs() -> AsyncIterator[tuple[Recorder, Recorder]]:
    clock.set_clock(clock.FrozenClock(T0))
    a, b = Recorder(), Recorder()
    events.subscribe("test.a", "TEST_EVT")(a.handle)
    events.subscribe("test.b")(b.handle)
    yield a, b
    events.unsubscribe("test.a")
    events.unsubscribe("test.b")


def dispatcher(max_attempts: int = 3) -> Dispatcher:
    return Dispatcher(Settings(outbox_max_attempts=max_attempts))


async def publish(value: str, entity: str | None = None, event_type: str = "TEST_EVT"):
    async with UnitOfWork() as s:
        return await events.publish(s, event_type, {"value": value}, entity_key=entity)


async def status_of(event_id) -> Outbox:
    async with UnitOfWork() as s:
        return (await s.execute(select(Outbox).where(Outbox.id == event_id))).scalar_one()


async def test_committed_event_delivered_exactly_once(subs):
    a, b = subs
    eid = await publish("x")
    d = dispatcher()
    await d.drain()
    await d.drain()
    assert a.calls == ["x"] and b.calls == ["x"]
    row = await status_of(eid)
    assert row.status == "DONE" and row.published_at is not None
    assert row.envelope["source_type"] == "SYSTEM_FACT"


async def test_rolled_back_event_never_delivered(subs):
    a, _ = subs
    with pytest.raises(RuntimeError):
        async with UnitOfWork() as s:
            await events.publish(s, "TEST_EVT", {"value": "y"})
            raise RuntimeError("业务失败")
    assert await count(Outbox) == 0
    await dispatcher().drain()
    assert a.calls == []


async def test_subscriber_filters_by_event_type(subs):
    a, b = subs
    await publish("z", event_type="OTHER_EVT")
    await dispatcher().drain()
    assert a.calls == [] and b.calls == ["z"]


async def test_failed_subscriber_retried_without_repeating_others(subs):
    a, b = subs
    a.fail_values.add("r")
    eid = await publish("r")
    d = dispatcher()
    await d.run_once()
    row = await status_of(eid)
    assert row.status == "PENDING" and row.attempts == 1 and "test.a" in row.last_error
    assert b.calls == ["r"]
    # 退避时间未到，不会重试
    await d.run_once()
    assert (await status_of(eid)).attempts == 1
    a.fail_values.clear()
    clock._clock.advance(timedelta(minutes=10))  # type: ignore[attr-defined]
    await d.run_once()
    assert (await status_of(eid)).status == "DONE"
    assert a.calls == ["r"] and b.calls == ["r"]  # b 没有被重复调用


async def test_max_attempts_marks_failed_and_replay(subs):
    a, _ = subs
    a.fail_values.add("f")
    eid = await publish("f")
    d = dispatcher(max_attempts=2)
    for _ in range(3):
        await d.run_once()
        clock._clock.advance(timedelta(minutes=10))  # type: ignore[attr-defined]
    assert (await status_of(eid)).status == FAILED
    a.fail_values.clear()
    assert await replay(eid)
    await d.drain()
    assert (await status_of(eid)).status == "DONE"
    assert a.calls == ["f"]


async def test_same_entity_events_keep_order(subs):
    a, _ = subs
    a.fail_values.add("first")
    e1 = await publish("first", entity="seat:1")
    clock._clock.advance(timedelta(seconds=1))  # type: ignore[attr-defined]
    e2 = await publish("second", entity="seat:1")
    e3 = await publish("other", entity="seat:2")
    await dispatcher().run_once()
    # 同一实体的后续事件等待前一个完成；其他实体不受影响
    assert (await status_of(e2)).status == "PENDING"
    assert (await status_of(e3)).status == "DONE"
    a.fail_values.clear()
    clock._clock.advance(timedelta(minutes=10))  # type: ignore[attr-defined]
    await dispatcher().drain()
    assert (await status_of(e1)).status == (await status_of(e2)).status == "DONE"
    assert a.calls == ["other", "first", "second"]


async def test_personal_data_rejected_in_payload():
    with pytest.raises(ValueError, match="个人资料"):
        async with UnitOfWork() as s:
            await events.publish(s, "TEST_EVT", {"user": {"phone": "13812345678"}})


async def _run_loop(done, seconds: float):  # type: ignore[no-untyped-def]
    """真实循环（轮询间隔 5 秒）跑到 done() 为真，返回用时和轮数。"""
    d = Dispatcher(Settings(outbox_poll_interval_seconds=5, outbox_max_attempts=3))
    rounds = 0
    once = d.run_once

    async def counted() -> int:
        nonlocal rounds
        rounds += 1
        return await once()

    d.run_once = counted  # type: ignore[method-assign]
    stop = asyncio.Event()
    started = time.perf_counter()
    task = asyncio.create_task(d.run_forever(stop))
    try:
        while not done() and time.perf_counter() - started < seconds:
            await asyncio.sleep(0.01)
        return time.perf_counter() - started, rounds
    finally:
        stop.set()
        d.wake()
        await task


async def test_backlog_and_chain_do_not_wait_for_poll(subs):
    """S32-AC-01：同一对象的 5 个事件、连环触发的 5 个事件，都不用等轮询。"""
    a, _ = subs

    async def chain(session, event: events.Event) -> None:
        n = int(event.payload["value"])
        a.calls.append(f"c{n}")
        if n < 5:
            await events.publish(session, "CHAIN_EVT", {"value": str(n + 1)})

    events.subscribe("test.chain", "CHAIN_EVT")(chain)
    try:
        for i in range(5):
            clock._clock.advance(timedelta(seconds=1))  # type: ignore[attr-defined]
            await publish(str(i), entity="seat:1")
        await publish("1", event_type="CHAIN_EVT")
        took, _rounds = await _run_loop(lambda: len(a.calls) >= 10, 4)
    finally:
        events.unsubscribe("test.chain")
    assert [c for c in a.calls if c[0] != "c"] == ["0", "1", "2", "3", "4"]
    assert [c for c in a.calls if c[0] == "c"] == ["c1", "c2", "c3", "c4", "c5"]
    assert took < 1


async def test_failing_event_does_not_spin(subs):
    """S32-AC-01：处理失败时按退避等待，不空转。"""
    a, _ = subs
    a.fail_values.add("bad")
    await publish("bad")
    _took, rounds = await _run_loop(lambda: False, 0.5)
    assert rounds <= 2
