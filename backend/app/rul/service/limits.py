"""基础查询的频率限制（S26 §3a）：滑动一分钟窗口，记在进程内存里。

后端按单进程部署（infra/backend.Dockerfile），重启后清零不影响安全；以后多进程部署要换成共享存储。
来源地址只在内存里做键，不写日志、不落库。
"""

from collections import deque
from datetime import datetime, timedelta

from app.core import clock
from app.core.errors import AppError

WINDOW = timedelta(minutes=1)
_KEYS_MAX = 10_000
_hits: dict[str, deque[datetime]] = {}


def reset() -> None:
    _hits.clear()


def _recent(key: str, now: datetime) -> deque[datetime]:
    hits = _hits.setdefault(key, deque())
    while hits and hits[0] <= now - WINDOW:
        hits.popleft()
    return hits


def check(limits: dict[str, int]) -> None:
    """每个键都没超过才各记一次；被拒绝的请求不计数，停下来一分钟内必定恢复。"""
    now = clock.now()
    if len(_hits) > _KEYS_MAX:
        for key in [k for k, v in _hits.items() if not v or v[-1] <= now - WINDOW]:
            del _hits[key]
    rows = [(_recent(key, now), most) for key, most in limits.items()]
    if any(len(hits) >= most for hits, most in rows):
        raise AppError("RUL_BASIC_TOO_MANY", "查询过于频繁，请一分钟后再试", status_code=429)
    for hits, _ in rows:
        hits.append(now)
