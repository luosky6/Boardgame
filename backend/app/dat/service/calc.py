"""店铺状况用到的纯计算（无数据库），单独单测。时间一律是带时区的 UTC。"""

from collections.abc import Iterable
from datetime import datetime, timedelta

Interval = tuple[datetime, datetime]


def overlap(a: Interval, b: Interval) -> float:
    """两个区间重叠的秒数。"""
    return max(0.0, (min(a[1], b[1]) - max(a[0], b[0])).total_seconds())


def clipped_seconds(intervals: Iterable[Interval], windows: list[Interval]) -> float:
    """每个区间与各窗口（互不重叠）的交集之和。"""
    return sum(overlap(i, w) for i in intervals for w in windows)


def total_seconds(intervals: Iterable[Interval]) -> float:
    return sum(max(0.0, (b - a).total_seconds()) for a, b in intervals)


def ratio(num: float, den: float) -> float | None:
    """分母为 0 时返回 None（缺失不等于 0）。"""
    return round(num / den, 4) if den else None


def mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def median(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    mid = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    return round(mid, 1)


def curve(
    intervals: list[Interval], window: Interval, step_minutes: int = 15
) -> list[tuple[datetime, int]]:
    """窗口内每 step 分钟一个点：该时刻处在区间内（含开始、不含结束）的个数。"""
    out = []
    t = window[0]
    step = timedelta(minutes=step_minutes)
    while t < window[1]:
        out.append((t, sum(1 for a, b in intervals if a <= t < b)))
        t += step
    return out
