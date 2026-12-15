"""经营预测（DAT-10，S15 spec；规则见 docs/data/forecast.md）。

只读：数据取自外部因素报表的按天数据（人次、经营收入、日子类型、校历、天气），
不存表。预测本身是纯函数，便于测试；缺失不当作 0，不营业的天不预测。
"""

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import AppError
from app.dat.schemas import DatSettings, ExternalDay, Forecast, ForecastDay
from app.dat.service import external, tracking
from app.str import service as str_service

BACKTEST_DAYS = 28
BACKTEST_MIN = 7


@dataclass(frozen=True)
class Params:
    weeks: int = 8
    min_samples: int = 3
    weather: bool = True
    weather_min_days: int = 5
    weather_cap: float = 0.3

    @classmethod
    def of(cls, st: DatSettings) -> Params:
        return cls(
            st.forecast_weeks,
            st.forecast_min_samples,
            st.forecast_weather,
            st.forecast_weather_min_days,
            st.forecast_weather_cap,
        )


@dataclass(frozen=True)
class Base:
    basis: str  # SAME_WEEKDAY / SAME_TYPE / TYPE_ONLY / INSUFFICIENT
    samples: int
    visits: float | None
    revenue: float | None


def _vacation(d: ExternalDay) -> bool:
    return d.school_kind == "VACATION"


def baseline(t: ExternalDay, history: list[ExternalDay], p: Params) -> Base:
    """同期均值（forecast.md §2.1）：按档找相似的营业日，第一档样本够就用。"""
    pool = [h for h in history if h.open and h.day < t.day]
    tiers = (
        (
            "SAME_WEEKDAY",
            lambda h: (
                h.day_type == t.day_type
                and h.day.weekday() == t.day.weekday()
                and _vacation(h) == _vacation(t)
            ),
        ),
        ("SAME_TYPE", lambda h: h.day_type == t.day_type and _vacation(h) == _vacation(t)),
        ("TYPE_ONLY", lambda h: h.day_type == t.day_type),
    )
    for name, ok in tiers:
        peers = [h for h in pool if ok(h)]
        if len(peers) >= p.min_samples:
            return Base(
                name,
                len(peers),
                mean(h.visits for h in peers),
                mean(h.revenue_fen for h in peers),
            )
    return Base("INSUFFICIENT", 0, None, None)


def weather_factors(
    t: ExternalDay, history: list[ExternalDay], p: Params
) -> tuple[float | None, float | None]:
    """天气修正系数（§2.2）：同天气历史日的 实际 / 同期均值 的平均，限制在 1 ± 上限。"""
    if not p.weather or t.weather is None:
        return None, None
    rv: list[float] = []
    rr: list[float] = []
    for h in history:
        if not h.open or h.weather is None or h.weather.kind != t.weather.kind or h.day >= t.day:
            continue
        # 每个历史日的同期均值只用它之前的天（和预测时一样）
        b = baseline(h, history, p)
        if b.visits:
            rv.append(h.visits / b.visits)
        if b.revenue:
            rr.append(h.revenue_fen / b.revenue)

    def clamp(xs: list[float]) -> float | None:
        if len(xs) < p.weather_min_days:
            return None
        return round(min(1 + p.weather_cap, max(1 - p.weather_cap, mean(xs))), 3)

    return clamp(rv), clamp(rr)


def predict(t: ExternalDay, history: list[ExternalDay], p: Params) -> ForecastDay:
    wk = t.weather.kind if t.weather else None
    if not t.open:
        return ForecastDay(
            day=t.day,
            open=False,
            day_type=t.day_type,
            school_kind=t.school_kind,
            weather_kind=wk,
            basis=None,
            samples=0,
            visits=None,
            revenue_fen=None,
            weather_factor_visits=None,
            weather_factor_revenue=None,
        )
    b = baseline(t, history, p)
    fv, fr = weather_factors(t, history, p) if b.visits is not None else (None, None)
    return ForecastDay(
        day=t.day,
        open=True,
        day_type=t.day_type,
        school_kind=t.school_kind,
        weather_kind=wk,
        basis=b.basis,  # type: ignore[arg-type]
        samples=b.samples,
        visits=None if b.visits is None else round(b.visits * (fv or 1), 1),
        revenue_fen=None if b.revenue is None else round(b.revenue * (fr or 1)),
        weather_factor_visits=fv,
        weather_factor_revenue=fr,
    )


def backtest(
    rows: list[ExternalDay], today: date, p: Params
) -> tuple[int, float | None, int | None]:
    """回测（§2.3）：最近 28 天里的营业日，每天只用它之前、回看窗口内的数据预测。"""
    past = [r for r in rows if r.open and today - timedelta(days=BACKTEST_DAYS) <= r.day < today]
    ev: list[float] = []
    er: list[float] = []
    for r in past:
        window = [h for h in rows if r.day - timedelta(weeks=p.weeks) <= h.day < r.day]
        f = predict(r, window, p)
        if f.visits is None or f.revenue_fen is None:
            continue
        ev.append(abs(f.visits - r.visits))
        er.append(abs(f.revenue_fen - r.revenue_fen))
    if len(ev) < BACKTEST_MIN:
        return len(ev), None, None
    return len(ev), round(mean(ev), 1), round(mean(er))


async def forecast(session: AsyncSession, days: int = 14) -> Forecast:
    limit = (await tracking.get_settings(session)).range_max_days
    if not 1 <= days <= limit:
        raise AppError("DAT_RANGE", f"预测天数 1~{limit} 天", details={"limit": limit})
    p = Params.of(await tracking.get_settings(session))
    today = await str_service.business_day(session)
    # 回测最早一天也要有完整的回看窗口
    start = today - timedelta(days=BACKTEST_DAYS) - timedelta(weeks=p.weeks)
    rep = await external.report(session, start, today + timedelta(days=days - 1))
    rows = rep.days
    history = [r for r in rows if today - timedelta(weeks=p.weeks) <= r.day < today]
    targets = [r for r in rows if r.day >= today]
    n, mv, mr = backtest(rows, today, p)
    return Forecast(
        generated_at=clock.now(),
        today=today,
        weeks=p.weeks,
        weather=p.weather,
        history_days=sum(1 for r in history if r.open),
        backtest_days=n,
        mae_visits=mv,
        mae_revenue_fen=mr,
        days=[predict(t, history, p) for t in targets],
    )
