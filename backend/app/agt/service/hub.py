"""工作台的进程内事件中转（S27d plan §3）。

一轮在后台协程里跑，事件推给正在看的页面；页面断开不影响这一轮。
只在单进程下成立（ADR 0014 复审条件：多实例时要换成数据库或消息队列）。
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Live:
    stop: bool = False
    done: bool = False
    in_model: bool = False
    queues: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)
    task: asyncio.Task[None] | None = None


_live: dict[uuid.UUID, Live] = {}


def start(turn_id: uuid.UUID) -> Live:
    live = _live[turn_id] = Live()
    return live


def get(turn_id: uuid.UUID) -> Live | None:
    return _live.get(turn_id)


def publish(turn_id: uuid.UUID, event: dict[str, Any]) -> None:
    live = _live.get(turn_id)
    if live is None:
        return
    for q in list(live.queues):
        q.put_nowait(event)


def subscribe(turn_id: uuid.UUID) -> asyncio.Queue[dict[str, Any]] | None:
    live = _live.get(turn_id)
    if live is None or live.done:
        return None
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    live.queues.add(q)
    return q


def unsubscribe(turn_id: uuid.UUID, q: asyncio.Queue[dict[str, Any]]) -> None:
    live = _live.get(turn_id)
    if live is not None:
        live.queues.discard(q)


def request_stop(turn_id: uuid.UUID) -> bool:
    """设停止标记；模型正在输出时直接取消（按预留结算）。返回这一轮是否还在跑。"""
    live = _live.get(turn_id)
    if live is None or live.done:
        return False
    live.stop = True
    publish(turn_id, {"type": "stopping"})
    if live.in_model and live.task is not None:
        live.task.cancel()
    return True


async def join(turn_id: uuid.UUID) -> None:
    """等这一轮跑完（测试用）。"""
    live = _live.get(turn_id)
    if live is not None and live.task is not None:
        await asyncio.shield(live.task)


def finish(turn_id: uuid.UUID) -> None:
    live = _live.pop(turn_id, None)
    if live is None:
        return
    live.done = True
    for q in list(live.queues):
        q.put_nowait({"type": "done"})


def running() -> list[uuid.UUID]:
    return list(_live)
