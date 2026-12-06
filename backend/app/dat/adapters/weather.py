"""天气适配器（DAT-09，S13d spec §3.3，硬性规则 6）。

- none（默认）：不抓取，天气只靠手工录入和导入。
- mock：按日期生成固定的假数据，只用于开发演示；写入时来源记 ADAPTER。
- 真实天气服务由接手方选定后实现（交接说明），密钥只放环境变量。
"""

import hashlib
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.core.config import get_settings


@dataclass(frozen=True)
class WeatherObs:
    kind: str  # SUNNY / CLOUDY / RAIN / SNOW / OTHER
    temp_high: int | None
    temp_low: int | None
    precipitation: bool


class WeatherProvider(Protocol):
    async def fetch(self, day: date) -> WeatherObs | None: ...


class NoneProvider:
    async def fetch(self, day: date) -> WeatherObs | None:
        return None


class MockProvider:
    """按日期哈希出固定结果：同一天总是同样的天气，气温随月份大致变化。"""

    async def fetch(self, day: date) -> WeatherObs | None:
        h = int(hashlib.sha256(day.isoformat().encode()).hexdigest()[:8], 16)
        kind = ("SUNNY", "SUNNY", "CLOUDY", "CLOUDY", "RAIN", "OTHER")[h % 6]
        if day.month in (12, 1, 2) and kind == "RAIN" and h % 3 == 0:
            kind = "SNOW"
        base = (4, 6, 11, 17, 22, 26, 30, 30, 26, 20, 13, 7)[day.month - 1]
        high = base + h % 5
        return WeatherObs(kind, high, high - 5 - h % 4, kind in ("RAIN", "SNOW"))


def weather_provider() -> WeatherProvider:
    if get_settings().weather_provider == "mock":
        return MockProvider()
    return NoneProvider()
