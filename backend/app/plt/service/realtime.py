"""实时变化信号（OPS-04，ADR 0008）：进程内广播给常驻平板 / 店员端的 SSE 连接。

信号只说明"哪一类数据变了"（board / tickets / exceptions / notifications / handover），
不带业务数据，
客户端收到后重新拉接口。只适用于单实例部署（ADR 0008 复审条件）。
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import on_commit

KINDS = ("board", "tickets", "exceptions", "notifications", "handover")
_queues: set[asyncio.Queue[str]] = set()


def broadcast(kind: str) -> None:
    for q in list(_queues):
        with contextlib.suppress(asyncio.QueueFull):
            q.put_nowait(kind)


def broadcast_after_commit(session: AsyncSession, *kinds: str) -> None:
    def fire() -> None:
        for k in kinds:
            broadcast(k)

    on_commit(session, fire)


@contextlib.asynccontextmanager
async def listen() -> AsyncIterator[asyncio.Queue[str]]:
    q: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
    _queues.add(q)
    try:
        yield q
    finally:
        _queues.discard(q)


def listeners() -> int:
    return len(_queues)
