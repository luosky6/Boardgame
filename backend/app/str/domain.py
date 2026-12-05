"""STR 的纯规则：营业时间与营业日（STR-01、billing-rules §2.2）。不依赖数据库和 FastAPI。"""

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from app.core import clock

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class DayHours(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open: time
    close: time  # close <= open 表示打烊时间在次日（跨午夜）

    @property
    def crosses_midnight(self) -> bool:
        return self.close <= self.open


class WeeklyHours(BaseModel):
    """按星期几设置；null 表示当天不营业。特殊日期暂不支持（S2 spec §4.6）。"""

    model_config = ConfigDict(extra="forbid")

    mon: DayHours | None = None
    tue: DayHours | None = None
    wed: DayHours | None = None
    thu: DayHours | None = None
    fri: DayHours | None = None
    sat: DayHours | None = None
    sun: DayHours | None = None

    def for_weekday(self, weekday: int) -> DayHours | None:
        return getattr(self, WEEKDAYS[weekday])

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def business_day(at: datetime, *, cutoff: time, tz: str) -> date:
    """某一时刻所属的营业日：当地时间早于切日时刻，算前一个营业日。"""
    local = clock.ensure_utc(at).astimezone(ZoneInfo(tz))
    day = local.date()
    if local.time() < cutoff:
        day -= timedelta(days=1)
    return day


def business_day_start(at: datetime, *, cutoff: time, tz: str) -> datetime:
    """某一时刻所属营业日的开始时刻（切日时刻，UTC）。"""
    day = business_day(at, cutoff=cutoff, tz=tz)
    return datetime.combine(day, cutoff, tzinfo=ZoneInfo(tz)).astimezone(UTC)


def business_hours_on(
    day: date, *, hours: WeeklyHours, tz: str
) -> tuple[datetime, datetime] | None:
    """营业日 day 的开门、打烊时刻（UTC）；当天不营业返回 None。"""
    h = hours.for_weekday(day.weekday())
    if h is None:
        return None
    zone = ZoneInfo(tz)
    opens = datetime.combine(day, h.open, zone)
    close_day = day + timedelta(days=1) if h.crosses_midnight else day
    closes = datetime.combine(close_day, h.close, zone)
    return opens.astimezone(UTC), closes.astimezone(UTC)


# ---------- 桌位简称（core-flow R35：访客编号前缀） ----------

_CODE_RE = re.compile(r"^([A-Za-z]+)0*(\d+)$")


def short_code(code: str, short_name: str | None) -> str:
    """访客编号用的桌号：有简称用简称；否则把"字母 + 数字"格式的编号去掉前导零（T001 → T1）。"""
    if short_name:
        return short_name
    m = _CODE_RE.match(code)
    return f"{m.group(1)}{int(m.group(2))}" if m else code
