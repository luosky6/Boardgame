"""后台任务的启动与停止：事件分发器和调度器，在应用 lifespan 中运行。"""

import asyncio
import contextlib

from app.core.config import Settings
from app.plt.dispatcher import Dispatcher
from app.plt.service import scheduler

_dispatcher: Dispatcher | None = None


def get_dispatcher() -> Dispatcher:
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = Dispatcher()
    return _dispatcher


class BackgroundRuntime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        # 已付款的玩家靠 ORDER_PAID 事件关闭。停定时任务时仍须消费业务事件。
        self._tasks = [
            asyncio.create_task(get_dispatcher().run_forever(self._stop), name="outbox"),
        ]
        if self.settings.scheduler_enabled:
            self._tasks.append(
                asyncio.create_task(scheduler.run_forever(self._stop), name="scheduler")
            )

    async def stop(self) -> None:
        self._stop.set()
        get_dispatcher().wake()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=10)
