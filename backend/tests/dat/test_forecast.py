"""S15 经营预测（S15 spec §4：S15-AC-01~04；规则 docs/data/forecast.md）。

预测是纯函数：用构造的按天数据测分档、天气修正、回测；接口只测范围、权限和参数。
"""

from datetime import date, datetime, timedelta

import pytest

from app.core.db import UnitOfWork
from app.dat.schemas import DatSettings, ExternalDay, ExternalReport, WeatherOut
from app.dat.service import forecast as fc
from app.dat.service import tracking
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, make_tables
from tests.txn.helpers import MANAGER

TODAY = date(2026, 12, 7)  # 星期一
P = fc.Params()


def day(
    d: date,
    visits: int = 0,
    revenue: int = 0,
    *,
    open: bool = True,
    kind: str | None = None,
    school: str | None = None,
) -> ExternalDay:
    w = (
        WeatherOut(day=d, kind=kind, source="MANUAL", updated_at=datetime(2026, 1, 1))  # type: ignore[arg-type]
        if kind
        else None
    )
    return ExternalDay(
        day=d,
        open=open,
        day_type="WEEKEND" if d.weekday() >= 5 else "WORKDAY",
        school_kind=school,  # type: ignore[arg-type]
        school_name=None,
        weather=w,
        visits=visits,
        revenue_fen=revenue,
    )


def weeks_back(n: int, weekday_offset: int = 0) -> list[date]:
    """TODAY 往前 n 周的同一个星期几（再加偏移）。"""
    return [TODAY - timedelta(weeks=i) + timedelta(days=weekday_offset) for i in range(1, n + 1)]


def test_baseline_tiers() -> None:
    """S15-AC-01：同星期够 3 天用第 1 档；不够退到同类型；再不够退到不分校历；都不够为数据不足。"""
    mondays = [day(d, 10, 1000) for d in weeks_back(3)]
    tuesdays = [day(d, 20, 3000) for d in weeks_back(3, 1)]
    t = day(TODAY)
    b = fc.baseline(t, mondays + tuesdays, P)
    assert (b.basis, b.samples, b.visits, b.revenue) == ("SAME_WEEKDAY", 3, 10, 1000)

    b = fc.baseline(t, mondays[:2] + tuesdays, P)
    assert (b.basis, b.samples, b.visits) == ("SAME_TYPE", 5, 16)

    # 目标是假期，历史都不是假期 → 前两档没有样本，退到只看日子类型
    b = fc.baseline(day(TODAY, school="VACATION"), mondays + tuesdays, P)
    assert (b.basis, b.samples) == ("TYPE_ONLY", 6)

    # 周末没有历史 → 数据不足；不营业的天不进样本
    sat = TODAY + timedelta(days=5)
    closed_sats = [day(d, 99, 99, open=False) for d in weeks_back(4, 5)]
    f = fc.predict(day(sat), mondays + closed_sats, P)
    assert (f.basis, f.visits, f.revenue_fen) == ("INSUFFICIENT", None, None)

    # 不营业的目标日不预测
    f = fc.predict(day(TODAY, open=False), mondays, P)
    assert (f.open, f.basis, f.visits) == (False, None, None)


def test_weather_factor() -> None:
    """S15-AC-02：同天气样本够时按比值修正并受上限约束；没录天气 / 样本不够 / 关闭时不修正。"""
    # 最近 8 周每天都营业：每 3 天一个雨天（6 人），其余晴天（10 人）
    hist = []
    for i in range(1, 8 * 7 + 1):
        d = TODAY - timedelta(days=i)
        rain = d.toordinal() % 3 == 0
        hist.append(
            day(d, 6 if rain else 10, 600 if rain else 1000, kind="RAIN" if rain else "SUNNY")
        )
    rainy = day(TODAY, kind="RAIN")
    f = fc.predict(rainy, hist, P)
    assert f.weather_factor_visits is not None and f.weather_factor_visits < 1
    assert f.weather_factor_visits >= 1 - P.weather_cap
    assert f.visits is not None and f.visits < 10

    # 上限 10%：系数被夹在 0.9
    tight = fc.Params(weather_cap=0.1, weather_min_days=3)
    assert fc.predict(rainy, hist, tight).weather_factor_visits == 0.9

    # 没录天气、关闭修正、同天气天数不够：都不修正
    assert fc.predict(day(TODAY), hist, P).weather_factor_visits is None
    assert fc.predict(rainy, hist, fc.Params(weather=False)).weather_factor_visits is None
    assert fc.predict(day(TODAY, kind="SNOW"), hist, P).weather_factor_revenue is None


def test_backtest() -> None:
    """S15-AC-03：回测每天只用之前的数据；样本不足 7 天时误差为空。"""
    start = TODAY - timedelta(days=28 + 8 * 7)
    rows = [day(start + timedelta(days=i), 10, 1000) for i in range((TODAY - start).days)]
    n, mv, mr = fc.backtest(rows, TODAY, P)
    assert n == 28 and mv == 0 and mr == 0  # 每天都一样，误差为 0

    # 历史只有最近 6 天：多数回测日样本不够，回测天数少于 7
    short = [r for r in rows if r.day >= TODAY - timedelta(days=6)]
    n, mv, mr = fc.backtest(short, TODAY, P)
    assert n < 7 and mv is None and mr is None

    # 未来的实际值不会泄露进回测：把今天以后改成很大的值，结果不变
    future = [day(TODAY + timedelta(days=i), 999, 99999) for i in range(3)]
    assert fc.backtest(rows + future, TODAY, P)[1] == 0


@pytest.mark.asyncio
async def test_api(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """S15-AC-04：接口范围 422、店员 403；不营业的天不预测；参数从设置读并可修改。"""
    await make_tables("T001")
    seen: dict[str, object] = {}

    async def report(session, first, last):  # type: ignore[no-untyped-def]
        seen["range"] = (first, last)
        n = (last - first).days + 1
        rows = [
            day(
                first + timedelta(days=i), 10, 1000, open=(first + timedelta(days=i)).weekday() != 6
            )
            for i in range(n)
        ]
        return ExternalReport(
            start=first,
            end=last,
            open_days=0,
            weather_days=0,
            school_days=0,
            by_day_type=[],
            by_school=[],
            by_weather=[],
            by_precipitation=[],
            days=rows,
        )

    async def business_day(session, at=None, store_id=None):  # type: ignore[no-untyped-def]
        return TODAY

    monkeypatch.setattr(fc.external, "report", report)
    monkeypatch.setattr(fc.str_service, "business_day", business_day)

    async with client(CLERK) as c:
        assert (await c.get("/api/v1/dat/forecast")).status_code == 403
    async with client(MANAGER) as c:
        assert (await c.get("/api/v1/dat/forecast?days=0")).status_code == 422
        assert (await c.get("/api/v1/dat/forecast?days=93")).status_code == 422
        assert (await c.get("/api/v1/dat/forecast?days=32")).status_code == 400
        r = await c.get("/api/v1/dat/forecast?days=7")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["today"] == str(TODAY) and len(body["days"]) == 7
        sunday = next(d for d in body["days"] if d["day"] == str(TODAY + timedelta(days=6)))
        assert sunday["open"] is False and sunday["visits"] is None
        monday = body["days"][0]
        assert monday["basis"] == "SAME_WEEKDAY" and monday["visits"] == 10
        assert body["mae_visits"] == 0
        assert seen["range"] == (TODAY - timedelta(days=28 + 8 * 7), TODAY + timedelta(days=6))

    async with UnitOfWork() as s:
        await tracking.put_settings(s, DatSettings(forecast_weeks=4), actor=MANAGER)
    async with client(MANAGER) as c:
        body = (await c.get("/api/v1/dat/forecast?days=1")).json()
        assert body["weeks"] == 4
        assert seen["range"] == (TODAY - timedelta(days=28 + 4 * 7), TODAY)
