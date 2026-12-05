"""时间：统一的"当前时间"入口。存储一律用 UTC，展示时转换为 Asia/Shanghai。

业务代码不得直接调用 datetime.now()，测试中可以用 FrozenClock 冻结时间。
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

DISPLAY_TZ = ZoneInfo("Asia/Shanghai")


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    """测试用：时间固定，可以手动推进。"""

    def __init__(self, at: datetime) -> None:
        self._at = ensure_utc(at)

    def now(self) -> datetime:
        return self._at

    def advance(self, delta: timedelta) -> None:
        self._at = self._at + delta


_clock: Clock = SystemClock()


def now() -> datetime:
    return _clock.now()


def set_clock(clock: Clock) -> None:
    global _clock
    _clock = clock


def reset_clock() -> None:
    set_clock(SystemClock())


def ensure_utc(value: datetime) -> datetime:
    """拒绝不带时区的时间，并统一转换为 UTC。"""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间必须带时区")
    return value.astimezone(UTC)


def to_display(value: datetime) -> datetime:
    return ensure_utc(value).astimezone(DISPLAY_TZ)
