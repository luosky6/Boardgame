"""S13d 外部数据（S13d spec §6：S13d-AC-01~06）。

报表里的人次、收入来自 SES、TXN 的 service，这里用替身固定下来，只验证本模块的拼接和分组。
"""

import uuid
from datetime import date, timedelta

import pytest

from app.core import clock
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.dat.schemas import SchoolPeriodIn, WeatherIn
from app.dat.service import external
from app.ses.service import SeatStat
from app.txn.schemas import DailyReport, DailyReportOut, HolidayItem, HolidaysIn
from app.txn.service.pricing import replace_holidays
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, error, make_tables
from tests.txn.helpers import MANAGER

pytestmark = pytest.mark.asyncio
D = date(2026, 11, 2)  # 星期一


async def put(day: date, **kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await external.put_weather(s, day, WeatherIn(**kw), actor=MANAGER)


async def period(name: str, kind: str, a: date, b: date):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await external.create_period(
            s,
            SchoolPeriodIn(name=name, kind=kind, start_day=a, end_day=b),  # type: ignore[arg-type]
            actor=MANAGER,
        )


async def weather(first: date = D, last: date = D + timedelta(days=30)):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return {w.day: w for w in await external.list_weather(s, first, last)}


@pytest.fixture(autouse=True)
async def store():  # type: ignore[no-untyped-def]
    await make_tables("T001")


async def test_weather_put_delete() -> None:
    """S13d-AC-01：录入、最低高于最高 422、修改覆盖、删除改回缺失。"""
    w = await put(D, kind="SUNNY", temp_high=20, temp_low=10)
    assert (w.kind, w.source, w.temp_high) == ("SUNNY", "MANUAL", 20)
    with pytest.raises(ValueError):
        WeatherIn(kind="RAIN", temp_high=5, temp_low=8)
    async with client(MANAGER) as c:
        r = await c.put(
            f"/api/v1/dat/weather/{D}", json={"kind": "RAIN", "temp_high": 5, "temp_low": 8}
        )
        assert r.status_code == 422
        r = await c.put(f"/api/v1/dat/weather/{D}", json={"kind": "RAIN", "precipitation": True})
        assert r.status_code == 200 and r.json()["kind"] == "RAIN" and r.json()["temp_high"] is None
        assert (await c.delete(f"/api/v1/dat/weather/{D}")).status_code == 204
    assert await weather() == {}


async def test_weather_import() -> None:
    """S13d-AC-02：中文天气名导入；有错行时整批不导入并给行号。"""
    head = "日期,天气,最高,最低,降水\n"
    good = head + "2026-11-02,晴,20,10,否\n2026-11-03,雨,15,9,是\n2026-11-04,阴,,,\n"
    bad = good + "2026-13-01,晴,1,0,否\n"
    async with client(MANAGER) as c:
        r = await c.post(
            "/api/v1/dat/weather/import", json={"csv": bad}, headers={"Idempotency-Key": "w1"}
        )
        assert r.status_code == 422 and r.json()["details"]["errors"][0]["line"] == 5
        assert await weather() == {}
        r = await c.post(
            "/api/v1/dat/weather/import", json={"csv": good}, headers={"Idempotency-Key": "w2"}
        )
        assert r.status_code == 200 and r.json()["rows"] == 3
    got = await weather()
    assert [(d.day, d.kind, d.precipitation, d.source) for d in got.values()] == [
        (D, "SUNNY", False, "IMPORT"),
        (D + timedelta(days=1), "RAIN", True, "IMPORT"),
        (D + timedelta(days=2), "CLOUDY", False, "IMPORT"),
    ]


async def test_school_periods_overlap() -> None:
    """S13d-AC-03：上课、其中的考试周、假期可以；假期压上课、同类型重叠 409。"""
    term = await period("秋季学期", "TERM", date(2026, 9, 1), date(2027, 1, 10))
    await period("期末", "EXAM", date(2026, 12, 28), date(2027, 1, 10))
    await period("寒假", "VACATION", date(2027, 1, 11), date(2027, 2, 20))
    assert (
        await error(period("错", "VACATION", date(2027, 1, 5), date(2027, 1, 20)))
    ).code == "DAT_SCHOOL_OVERLAP"
    assert (
        await error(period("错", "TERM", date(2027, 1, 1), date(2027, 1, 2)))
    ).status_code == 409
    async with client(MANAGER) as c:
        r = await c.put(
            f"/api/v1/dat/school-periods/{term.id}",
            json={
                "name": "秋季学期",
                "kind": "TERM",
                "start_day": "2026-09-01",
                "end_day": "2027-01-08",
                "version": 1,
            },
            headers={"Idempotency-Key": "p1"},
        )
        assert r.status_code == 200 and r.json()["version"] == 2
        assert len((await c.get("/api/v1/dat/school-periods")).json()) == 3


async def test_report_groups(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """S13d-AC-04：每天因素正确；分组天数、日均；缺失单独成组；覆盖率；不营业的天不进分组。"""
    days = [D + timedelta(days=i) for i in range(7)]  # 11/2 一 ~ 11/8 日
    visits = {days[0]: 2, days[1]: 4, days[2]: 6, days[5]: 10, days[6]: 3}
    revenue = {days[0]: 1000, days[1]: 3000, days[2]: 2000, days[5]: 9000}

    async def stat_seats(session, first, last, window=None):  # type: ignore[no-untyped-def]
        return [
            SeatStat(uuid.uuid4(), uuid.uuid4(), d, T0, None, "CLOSED", frozenset(), False)
            for d, n in visits.items()
            for _ in range(n)
        ]

    async def daily_report(session, first, last):  # type: ignore[no-untyped-def]
        rows = [DailyReport(business_day=d, revenue_fen=v) for d, v in revenue.items()]
        total = DailyReport(business_day=None)
        zero = {"wallet_principal_fen": 0, "wallet_bonus_fen": 0, "debt_outstanding_fen": 0}
        return DailyReportOut(days=rows, total=total, **zero)

    async def hours(session, day, store_id=None):  # type: ignore[no-untyped-def]
        return None if day == days[6] else (T0, T0 + timedelta(hours=12))

    monkeypatch.setattr("app.ses.service.stat_seats", stat_seats)
    monkeypatch.setattr("app.txn.service.daily_report", daily_report)
    monkeypatch.setattr("app.str.service.business_hours_on", hours)

    async with UnitOfWork() as s:
        await replace_holidays(
            s,
            HolidaysIn(year=2026, items=[HolidayItem(day=days[2], day_type="HOLIDAY")]),
            actor=MANAGER,
        )
    await put(days[0], kind="SUNNY", temp_high=20, temp_low=10)
    await put(days[1], kind="SUNNY")
    await put(days[2], kind="RAIN", precipitation=True)
    await period("秋季学期", "TERM", date(2026, 9, 1), days[1])
    await period("运动会假", "VACATION", days[5], days[6])

    async with UnitOfWork() as s:
        rep = await external.report(s, days[0], days[6])
    by = {r.day: r for r in rep.days}
    assert by[days[2]].day_type == "HOLIDAY" and by[days[5]].day_type == "WEEKEND"
    assert by[days[0]].school_kind == "TERM" and by[days[3]].school_kind is None
    assert not by[days[6]].open and by[days[6]].visits == 3
    assert (rep.open_days, rep.weather_days, rep.school_days) == (6, 3, 3)
    g = {x.key: x for x in rep.by_weather}
    assert (g["SUNNY"].days, g["SUNNY"].avg_visits, g["SUNNY"].avg_revenue_fen) == (2, 3.0, 2000)
    assert (g["NONE"].days, g["NONE"].avg_visits) == (3, round(10 / 3, 1))
    assert g["SNOW"].days == 0 and g["SNOW"].avg_visits is None
    dt = {x.key: x.days for x in rep.by_day_type}
    assert dt == {"WORKDAY": 4, "WEEKEND": 1, "HOLIDAY": 1}
    sc = {x.key: x.days for x in rep.by_school}
    assert sc == {"TERM": 2, "EXAM": 0, "VACATION": 1, "NONE": 3}
    assert {x.key: x.days for x in rep.by_precipitation} == {"YES": 1, "NO": 2, "NONE": 3}
    async with UnitOfWork() as s:
        assert (
            await error(external.report(s, days[0], days[0] + timedelta(days=400)))
        ).code == "DAT_RANGE"


async def test_adapter_fetch(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """S13d-AC-05：mock 补昨天、今天，不覆盖手工；none 不写。"""
    async with UnitOfWork() as s:
        assert await external.fetch_missing(s) == 0  # 默认 none
    async with UnitOfWork() as s:
        today = await external.str_service.business_day(s, clock.now())
    await put(today, kind="SNOW", temp_high=1, temp_low=-3)
    monkeypatch.setattr(get_settings(), "weather_provider", "mock")
    async with UnitOfWork() as s:
        assert await external.fetch_missing(s) == 1
    got = await weather(today - timedelta(days=1), today)
    assert got[today].source == "MANUAL" and got[today].kind == "SNOW"
    assert got[today - timedelta(days=1)].source == "ADAPTER"
    async with UnitOfWork() as s:
        assert await external.fetch_missing(s) == 1  # 适配器的可以被自己刷新
    assert len(await weather(today - timedelta(days=1), today)) == 2


async def test_permissions() -> None:
    """S13d-AC-06：店员不能录入天气、看报表。"""
    async with client(CLERK) as c:
        assert (await c.put(f"/api/v1/dat/weather/{D}", json={"kind": "SUNNY"})).status_code == 403
        assert (await c.get(f"/api/v1/dat/external-report?start={D}&end={D}")).status_code == 403
    async with client(MANAGER) as c:
        r = await c.get(f"/api/v1/dat/external-report?start={D}&end={D}")
        assert r.status_code == 200 and len(r.json()["days"]) == 1
