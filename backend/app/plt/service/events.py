"""领域事件：发布与订阅（见 docs/architecture/events.md）。

- `publish()` 在当前事务内写入 outbox；事务提交后唤醒分发器。事务回滚则事件不存在。
- `subscribe()` 登记订阅者。订阅者必须幂等：分发器用 consumed_event 保证同一事件
  对同一订阅者只成功处理一次。
- payload 只放 ID 和必要的业务字段，禁止放个人资料（发布时检查）。
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import on_commit
from app.core.ids import new_id
from app.core.logging import SENSITIVE_KEYS
from app.core.store import current_store_id
from app.plt.models import Outbox

SOURCE_TYPES = frozenset(
    {
        "SYSTEM_FACT",
        "DEVICE_OBSERVATION",
        "STAFF_REPORTED",
        "USER_REPORTED",
        "INFERRED",
        "EXTERNAL",
    }
)


@dataclass(frozen=True)
class Event:
    event_id: uuid.UUID
    event_type: str
    schema_version: int
    store_id: uuid.UUID | None
    occurred_at: datetime
    payload: dict[str, Any]
    envelope: dict[str, Any]


Handler = Callable[[AsyncSession, Event], Awaitable[None]]


@dataclass(frozen=True)
class Subscriber:
    consumer: str
    event_types: frozenset[str]  # 为空表示订阅全部事件
    handler: Handler

    def accepts(self, event_type: str) -> bool:
        return not self.event_types or event_type in self.event_types


_subscribers: dict[str, Subscriber] = {}
_wake_callbacks: list[Callable[[], None]] = []


def subscribe(consumer: str, *event_types: str) -> Callable[[Handler], Handler]:
    """登记订阅者：@subscribe("ops.exception", "STAFF_CHECKOUT_DEBT")。不写事件类型表示全部。"""

    def decorator(handler: Handler) -> Handler:
        if consumer in _subscribers:
            raise ValueError(f"订阅者 {consumer} 已经登记过")
        _subscribers[consumer] = Subscriber(consumer, frozenset(event_types), handler)
        return handler

    return decorator


def unsubscribe(consumer: str) -> None:
    _subscribers.pop(consumer, None)


def subscribers_for(event_type: str) -> list[Subscriber]:
    return [s for s in _subscribers.values() if s.accepts(event_type)]


def on_publish_committed(callback: Callable[[], None]) -> None:
    """分发器登记"有新事件"的唤醒回调。"""
    _wake_callbacks.append(callback)


def _wake() -> None:
    for cb in _wake_callbacks:
        cb()


def _check_no_personal_data(value: Any, path: str = "payload") -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in SENSITIVE_KEYS:
                raise ValueError(f"事件 {path}.{k} 是个人资料字段，禁止写入事件")
            _check_no_personal_data(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _check_no_personal_data(v, f"{path}[{i}]")


async def publish(
    session: AsyncSession,
    event_type: str,
    payload: dict[str, Any],
    *,
    entity_refs: dict[str, str] | None = None,
    entity_key: str | None = None,
    actor: Principal | None = None,
    source_type: str = "SYSTEM_FACT",
    source_method: str = "api",
    idempotency_key: str | None = None,
    correction_of: uuid.UUID | None = None,
    schema_version: int = 1,
    occurred_at: datetime | None = None,
    store_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """在当前事务内写入一条事件。entity_key 相同的事件按 occurred_at 顺序投递。"""
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"未知的 source_type：{source_type}")
    _check_no_personal_data(payload)
    event_id = new_id()
    occurred = clock.ensure_utc(occurred_at) if occurred_at else clock.now()
    store = store_id or current_store_id()
    envelope = {
        "event_id": str(event_id),
        "event_type": event_type,
        "schema_version": schema_version,
        "store_id": str(store),
        "entity_refs": entity_refs or {},
        "occurred_at": occurred.isoformat(),
        "received_at": clock.now().isoformat(),
        "source_type": source_type,
        "source_method": source_method,
        "actor": {"type": actor.actor_type, "id": actor.actor_id} if actor else None,
        "idempotency_key": idempotency_key,
        "correction_of": str(correction_of) if correction_of else None,
    }
    session.add(
        Outbox(
            id=event_id,
            event_type=event_type,
            schema_version=schema_version,
            store_id=store,
            entity_key=entity_key,
            occurred_at=occurred,
            payload=payload,
            envelope=envelope,
            next_attempt_at=clock.now(),
        )
    )
    await session.flush()
    on_commit(session, _wake)
    return event_id
