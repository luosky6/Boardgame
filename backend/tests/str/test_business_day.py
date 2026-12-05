"""S2-AC-07：营业日与营业时间（切日时刻默认 06:00，跨午夜营业）。"""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.str.domain import (
    DayHours,
    WeeklyHours,
    business_day,
    business_day_start,
    business_hours_on,
)

TZ = "Asia/Shanghai"


def _sh(y, m, d, hh, mm):  # 上海当地时间
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(TZ))


@pytest.mark.parametrize(
    ("local", "expected"),
    [
        ((2026, 12, 6, 5, 59), date(2026, 12, 5)),  # 切日前一分钟 → 前一个营业日
        ((2026, 12, 6, 6, 0), date(2026, 12, 6)),  # 切日时刻 → 当天
        ((2026, 12, 5, 23, 30), date(2026, 12, 5)),
        ((2026, 12, 2, 1, 0), date(2026, 12, 1)),  # 跨月前后
    ],
)
def test_business_day_cutoff(local, expected):
    assert business_day(_sh(*local), cutoff=time(6, 0), tz=TZ) == expected


def test_business_day_cross_month_and_midnight_cutoff():
    at = datetime(2026, 11, 30, 18, 30, tzinfo=UTC)  # 上海 12-01 02:30
    assert business_day(at, cutoff=time(6, 0), tz=TZ) == date(2026, 11, 30)
    assert business_day(at, cutoff=time(0, 0), tz=TZ) == date(2026, 12, 1)


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        business_day(datetime(2026, 12, 6, 5, 0), cutoff=time(6, 0), tz=TZ)  # noqa: DTZ001


def test_hours_cross_midnight_and_closed_day():
    hours = WeeklyHours(sat=DayHours(open=time(12, 0), close=time(2, 0)))
    opens, closes = business_hours_on(date(2026, 12, 5), hours=hours, tz=TZ)  # 周六
    assert opens == datetime(2026, 12, 5, 4, 0, tzinfo=UTC)
    assert closes == datetime(2026, 12, 5, 18, 0, tzinfo=UTC)  # 周日 02:00 上海
    assert business_hours_on(date(2026, 12, 7), hours=hours, tz=TZ) is None  # 周一不营业


@pytest.mark.parametrize(
    ("local", "start_local"),
    [
        ((2026, 12, 6, 5, 59), (2026, 12, 5, 6, 0)),  # 凌晨仍属前一营业日
        ((2026, 12, 6, 6, 0), (2026, 12, 6, 6, 0)),
        ((2026, 12, 6, 23, 0), (2026, 12, 6, 6, 0)),
    ],
)
def test_business_day_start(local, start_local):
    """S4：修正开始时间的下限 = 本营业日开始时刻（UTC）。"""
    start = business_day_start(_sh(*local), cutoff=time(6, 0), tz=TZ)
    assert start == _sh(*start_local)
    assert start.tzinfo == UTC
