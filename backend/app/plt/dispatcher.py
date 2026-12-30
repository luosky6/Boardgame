"""outbox 事件分发器（PLT 内部实现，其他模块不直接使用）。

- 事务提交后被唤醒，另有定时轮询兜底。
- 每个事件在一个事务里处理：用 FOR UPDATE SKIP LOCKED 锁住事件行，多实例不会重复处理。
- 每个订阅者在自己的保存点里执行，并写入 consumed_event；一个订阅者失败不影响其他订阅者。
- 有订阅者失败时按退避策略重试；超过次数标记为 FAILED，可以手工重放。
- entity_key 相同的事件严格按顺序：前面的事件未完成（含 FAILED）时，后面的事件等待。
"""

import asyncio
import logging
import traceback
import uuid
from datetime import timedelta

from sqlalchemy import and_, exists, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import clock
from app.core.config import Settings, get_settings
from app.core.db import UnitOfWork
from app.core.logging import mask_text
from app.plt.models import ConsumedEvent, Outbox
from app.plt.service import events

logger = logging.getLogger("app.plt.dispatcher")

PENDING, DONE, FAILED = "PENDING", "DONE", "FAILED"


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(2**attempts, 300))


class Dispatcher:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._wake = asyncio.Event()
        events.on_publish_committed(self.wake)

    def wake(self) -> None:
        self._wake.set()

    async def _candidate_ids(self) -> list[uuid.UUID]:
        earlier = aliased(Outbox)
        blocked = exists().where(
            and_(
                earlier.entity_key == Outbox.entity_key,
                earlier.status.in_([PENDING, FAILED]),
                tuple_(earlier.occurred_at, earlier.id) < tuple_(Outbox.occurred_at, Outbox.id),
            )
        )
        async with UnitOfWork() as s:
            rows = await s.execute(
                select(Outbox.id)
                .where(
                    Outbox.status == PENDING,
                    Outbox.next_attempt_at <= clock.now(),
                    ~blocked,
                )
                .order_by(Outbox.occurred_at, Outbox.id)
                .limit(self.settings.outbox_batch_size)
            )
            return list(rows.scalars())

    async def run_once(self) -> int:
        """处理一批到期的事件，返回成功完成的数量。"""
        done = 0
        for event_id in await self._candidate_ids():
            if await self._process(event_id):
                done += 1
        return done

    async def drain(self, max_rounds: int = 20) -> None:
        """测试用：一直处理到没有可处理的事件。"""
        for _ in range(max_rounds):
            if await self.run_once() == 0:
                return

    async def _process(self, event_id: uuid.UUID) -> bool:
        async with UnitOfWork() as s:
            row = (
                await s.execute(
                    select(Outbox)
                    .where(Outbox.id == event_id, Outbox.status == PENDING)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if row is None:
                return False
            event = events.Event(
                event_id=row.id,
                event_type=row.event_type,
                schema_version=row.schema_version,
                store_id=row.store_id,
                occurred_at=row.occurred_at,
                payload=row.payload,
                envelope=row.envelope,
            )
            errors = []
            for sub in events.subscribers_for(row.event_type):
                if await self._already_consumed(s, sub.consumer, row.id):
                    continue
                try:
                    async with s.begin_nested():
                        await sub.handler(s, event)
                        await s.execute(
                            insert(ConsumedEvent)
                            .values(consumer=sub.consumer, event_id=row.id)
                            .on_conflict_do_nothing()
                        )
                except Exception:  # noqa: BLE001 — 记录后重试，不影响其他订阅者
                    logger.exception(
                        "订阅者处理失败",
                        extra={"consumer": sub.consumer, "event_type": row.event_type},
                    )
                    # 会存进数据库，按日志的规则遮盖（S49）
                    detail = mask_text(traceback.format_exc(limit=3))
                    errors.append(f"{sub.consumer}: {detail}")

            now = clock.now()
            if not errors:
                row.status, row.published_at, row.last_error = DONE, now, None
                return True
            row.attempts += 1
            row.last_error = "\n".join(errors)[-4000:]
            if row.attempts >= self.settings.outbox_max_attempts:
                row.status = FAILED
            else:
                row.next_attempt_at = now + backoff(row.attempts)
            return False

    @staticmethod
    async def _already_consumed(s: AsyncSession, consumer: str, event_id: uuid.UUID) -> bool:
        return (
            await s.execute(
                select(ConsumedEvent.event_id).where(
                    ConsumedEvent.consumer == consumer, ConsumedEvent.event_id == event_id
                )
            )
        ).first() is not None

    async def run_forever(self, stop: asyncio.Event) -> None:
        interval = self.settings.outbox_poll_interval_seconds
        while not stop.is_set():
            # 先清信号再处理：处理期间提交的事件会重新唤醒，不会漏掉
            self._wake.clear()
            try:
                # 有进展就马上再来一轮：同一对象的下一个事件、订阅者新发布的事件都不用等轮询
                if await self.run_once():
                    continue
            except Exception:  # noqa: BLE001 — 分发循环不能因为单次错误退出
                logger.exception("事件分发出错")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
            except TimeoutError:
                pass


async def replay(event_id: uuid.UUID) -> bool:
    """把一个 FAILED 的事件重新放回队列。已经成功的订阅者不会重复执行。"""
    async with UnitOfWork() as s:
        result = await s.execute(
            update(Outbox)
            .where(Outbox.id == event_id, Outbox.status == FAILED)
            .values(status=PENDING, attempts=0, next_attempt_at=clock.now(), last_error=None)
        )
        return bool(result.rowcount)
