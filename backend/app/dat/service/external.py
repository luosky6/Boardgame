"""外部数据（DAT-09，S13d spec）：天气、校历的维护，适配器抓取，外部因素报表。

- 节假日沿用 TXN 的节假日日历（只读）；天气、校历是 DAT 自己的表，来源分层 EXTERNAL。
- 缺失不当作 0：没有天气、没有校历的天在报表里单独成组（"NONE"）。
"""

import csv
import io
import uuid
from collections import defaultdict
from datetime import date, timedelta

from pydantic import ValidationError
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.adapters.weather import weather_provider
from app.dat.models import SCHOOL_KINDS, WEATHER_KINDS, SchoolPeriod, WeatherDay
from app.dat.schemas import (
    ExternalDay,
    ExternalReport,
    FactorGroup,
    SchoolPeriodIn,
    SchoolPeriodOut,
    SchoolPeriodUpdate,
    WeatherImportResult,
    WeatherIn,
    WeatherOut,
)
from app.dat.service import tracking
from app.plt.service import audit
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn

IMPORT_MAX_ROWS = 400
TXN_CHUNK = 62  # 日报一次最多 62 天
WEATHER_NAMES = {
    "晴": "SUNNY",
    "多云": "CLOUDY",
    "阴": "CLOUDY",
    "雨": "RAIN",
    "雪": "SNOW",
    "其他": "OTHER",
}
YES = {"是", "有", "1", "y", "yes", "true"}
NO = {"否", "无", "0", "n", "no", "false", ""}


# ---------- 天气 ----------


def _weather_out(w: WeatherDay) -> WeatherOut:
    return WeatherOut(
        day=w.day,
        kind=w.kind,  # type: ignore[arg-type]
        temp_high=w.temp_high,
        temp_low=w.temp_low,
        precipitation=w.precipitation,
        source=w.source,  # type: ignore[arg-type]
        updated_at=w.updated_at,
    )


async def list_weather(session: AsyncSession, first: date, last: date) -> list[WeatherOut]:
    await _check_range(session, first, last)
    rows = await session.scalars(
        select(WeatherDay)
        .where(
            WeatherDay.store_id == current_store_id(),
            WeatherDay.day >= first,
            WeatherDay.day <= last,
        )
        .order_by(WeatherDay.day)
    )
    return [_weather_out(w) for w in rows]


async def _upsert(
    session: AsyncSession,
    day: date,
    data: WeatherIn,
    source: str,
    actor_id: str | None,
    *,
    keep_human: bool = False,
) -> bool:
    """写入一天；keep_human=True 时（适配器）不覆盖手工、导入的记录。返回是否写入。"""
    values = {
        "kind": data.kind,
        "temp_high": data.temp_high,
        "temp_low": data.temp_low,
        "precipitation": data.precipitation,
        "source": source,
        "updated_by": actor_id,
        "updated_at": clock.now(),
    }
    stmt = insert(WeatherDay).values(id=new_id(), store_id=current_store_id(), day=day, **values)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_weather_day",
        set_=values,
        where=(WeatherDay.source == "ADAPTER") if keep_human else None,
    ).returning(WeatherDay.id)
    return await session.scalar(stmt) is not None


async def put_weather(
    session: AsyncSession, day: date, data: WeatherIn, *, actor: Principal
) -> WeatherOut:
    before = await session.scalar(
        select(WeatherDay).where(WeatherDay.store_id == current_store_id(), WeatherDay.day == day)
    )
    before_json = _weather_out(before).model_dump(mode="json") if before else None
    await _upsert(session, day, data, "MANUAL", actor.actor_id)
    await audit.record(
        session,
        actor=actor,
        action="dat.weather.put",
        target_type="weather_day",
        target_id=day.isoformat(),
        before=before_json,
        after=data.model_dump(mode="json"),
    )
    w = await session.scalar(
        select(WeatherDay)
        .where(WeatherDay.store_id == current_store_id(), WeatherDay.day == day)
        .execution_options(populate_existing=True)
    )
    assert w is not None
    return _weather_out(w)


async def delete_weather(session: AsyncSession, day: date, *, actor: Principal) -> None:
    w = await session.scalar(
        select(WeatherDay).where(WeatherDay.store_id == current_store_id(), WeatherDay.day == day)
    )
    if w is None:
        return
    before = _weather_out(w).model_dump(mode="json")
    await session.delete(w)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.weather.delete",
        target_type="weather_day",
        target_id=day.isoformat(),
        before=before,
    )


def _parse_csv(raw: str) -> tuple[list[tuple[date, WeatherIn]], list[dict[str, object]]]:
    rows: list[tuple[date, WeatherIn]] = []
    errors: list[dict[str, object]] = []
    seen: set[date] = set()
    reader = csv.reader(io.StringIO(raw.strip().lstrip("﻿")))
    for n, cells in enumerate(reader, start=1):
        cells = [c.strip() for c in cells]
        if not any(cells):
            continue
        if n == 1 and cells[0] in ("日期", "day", "date"):
            continue  # 表头
        if len(rows) + len(errors) >= IMPORT_MAX_ROWS:
            errors.append({"line": n, "reason": f"最多 {IMPORT_MAX_ROWS} 行"})
            break
        cells += [""] * (5 - len(cells))
        try:
            day = date.fromisoformat(cells[0])
        except ValueError:
            errors.append({"line": n, "reason": "日期格式应为 2026-12-07"})
            continue
        kind = WEATHER_NAMES.get(cells[1], cells[1].upper())
        if kind not in WEATHER_KINDS:
            errors.append({"line": n, "reason": "天气应为 晴 / 多云 / 阴 / 雨 / 雪 / 其他"})
            continue
        rain = cells[4].lower()
        if rain not in YES | NO:
            errors.append({"line": n, "reason": "降水应为 是 / 否"})
            continue
        try:
            data = WeatherIn(
                kind=kind,  # type: ignore[arg-type]
                temp_high=int(cells[2]) if cells[2] else None,
                temp_low=int(cells[3]) if cells[3] else None,
                precipitation=rain in YES,
            )
        except ValueError, ValidationError:
            errors.append({"line": n, "reason": "气温应为 -50~60 的整数，最低不高于最高"})
            continue
        if day in seen:
            errors.append({"line": n, "reason": "日期重复"})
            continue
        seen.add(day)
        rows.append((day, data))
    return rows, errors


async def import_weather(
    session: AsyncSession, raw: str, *, actor: Principal
) -> WeatherImportResult:
    rows, errors = _parse_csv(raw)
    if errors:
        raise AppError(
            "DAT_IMPORT_INVALID",
            f"有 {len(errors)} 行不对，整批没有导入",
            status_code=422,
            details={"errors": errors[:50]},
        )
    if not rows:
        raise AppError("DAT_IMPORT_INVALID", "没有可导入的行", status_code=422)
    for day, data in rows:
        await _upsert(session, day, data, "IMPORT", actor.actor_id)
    days = sorted(d for d, _ in rows)
    await audit.record(
        session,
        actor=actor,
        action="dat.weather.import",
        target_type="weather_day",
        target_id=f"{days[0]}~{days[-1]}",
        after={"rows": len(rows)},
    )
    return WeatherImportResult(rows=len(rows))


async def fetch_missing(session: AsyncSession) -> int:
    """定时任务：昨天、今天没有手工 / 导入记录的，用适配器补上。返回写入天数。"""
    provider = weather_provider()
    today = await str_service.business_day(session, clock.now())
    written = 0
    for day in (today - timedelta(days=1), today):
        obs = await provider.fetch(day)
        if obs is None:
            continue
        data = WeatherIn(
            kind=obs.kind,  # type: ignore[arg-type]
            temp_high=obs.temp_high,
            temp_low=obs.temp_low,
            precipitation=obs.precipitation,
        )
        if await _upsert(session, day, data, "ADAPTER", None, keep_human=True):
            written += 1
    return written


# ---------- 校历 ----------


def _period_out(p: SchoolPeriod) -> SchoolPeriodOut:
    return SchoolPeriodOut(
        id=p.id,
        name=p.name,
        kind=p.kind,  # type: ignore[arg-type]
        start_day=p.start_day,
        end_day=p.end_day,
        version=p.version,
    )


async def list_periods(session: AsyncSession) -> list[SchoolPeriodOut]:
    rows = await session.scalars(
        select(SchoolPeriod)
        .where(SchoolPeriod.store_id == current_store_id())
        .order_by(SchoolPeriod.start_day.desc())
    )
    return [_period_out(p) for p in rows]


def _clashes(a: str, b: str) -> bool:
    """同类型不能重叠；假期不能与上课、考试周重叠；考试周可以落在上课里。"""
    return a == b or "VACATION" in (a, b)


async def _check_overlap(
    session: AsyncSession, data: SchoolPeriodIn, exclude: uuid.UUID | None = None
) -> None:
    store = current_store_id()
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"dat.school:{store}"}
    )
    stmt = select(SchoolPeriod).where(
        SchoolPeriod.store_id == store,
        SchoolPeriod.start_day <= data.end_day,
        SchoolPeriod.end_day >= data.start_day,
    )
    if exclude is not None:
        stmt = stmt.where(SchoolPeriod.id != exclude)
    for p in await session.scalars(stmt):
        if _clashes(p.kind, data.kind):
            raise Conflict(
                "DAT_SCHOOL_OVERLAP",
                f"与「{p.name}」（{p.start_day}~{p.end_day}）重叠",
                details={"id": str(p.id)},
            )


async def create_period(
    session: AsyncSession, data: SchoolPeriodIn, *, actor: Principal
) -> SchoolPeriodOut:
    await _check_overlap(session, data)
    p = SchoolPeriod(
        id=new_id(),
        store_id=current_store_id(),
        created_at=clock.now(),
        version=1,
        **data.model_dump(),
    )
    session.add(p)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.school.create",
        target_type="school_period",
        target_id=p.id,
        after=data.model_dump(mode="json"),
    )
    return _period_out(p)


async def _period(session: AsyncSession, pid: uuid.UUID) -> SchoolPeriod:
    p = await session.scalar(
        select(SchoolPeriod)
        .where(SchoolPeriod.id == pid, SchoolPeriod.store_id == current_store_id())
        .with_for_update()
    )
    if p is None:
        raise NotFound("DAT_SCHOOL_NOT_FOUND", "校历时段不存在")
    return p


async def update_period(
    session: AsyncSession, pid: uuid.UUID, data: SchoolPeriodUpdate, *, actor: Principal
) -> SchoolPeriodOut:
    p = await _period(session, pid)
    if p.version != data.version:
        raise Conflict("DAT_VERSION_CONFLICT", "已在别处修改，请刷新后重试")
    await _check_overlap(session, data, exclude=pid)
    before = _period_out(p).model_dump(mode="json", exclude={"id", "version"})
    p.name, p.kind, p.start_day, p.end_day = data.name, data.kind, data.start_day, data.end_day
    p.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.school.update",
        target_type="school_period",
        target_id=p.id,
        before=before,
        after=data.model_dump(mode="json", exclude={"version"}),
    )
    return _period_out(p)


async def delete_period(session: AsyncSession, pid: uuid.UUID, *, actor: Principal) -> None:
    p = await _period(session, pid)
    before = _period_out(p).model_dump(mode="json")
    await session.execute(delete(SchoolPeriod).where(SchoolPeriod.id == pid))
    await audit.record(
        session,
        actor=actor,
        action="dat.school.delete",
        target_type="school_period",
        target_id=pid,
        before=before,
    )


# ---------- 报表 ----------


async def _check_range(session: AsyncSession, first: date, last: date) -> None:
    """外部因素日期范围校验（dat.settings.external_report_max_days）。"""
    limit = (await tracking.get_settings(session)).external_report_max_days
    if last < first or (last - first).days + 1 > limit:
        raise AppError(
            "DAT_RANGE",
            f"日期范围要从早到晚，最长 {limit} 天",
            details={"limit": limit},
        )


def day_type(day: date, holidays: dict[date, str]) -> str:
    """节假日日历优先（节假日 / 调休工作日），否则周六日为周末（与计价一致）。"""
    if day in holidays:
        return "HOLIDAY" if holidays[day] == "HOLIDAY" else "WORKDAY"
    return "WEEKEND" if day.weekday() >= 5 else "WORKDAY"


def school_of(day: date, periods: list[SchoolPeriod]) -> SchoolPeriod | None:
    """考试周优先于上课；假期与两者不重叠。"""
    hits = [p for p in periods if p.start_day <= day <= p.end_day]
    hits.sort(key=lambda p: {"EXAM": 0, "VACATION": 1, "TERM": 2}[p.kind])
    return hits[0] if hits else None


def _group(  # type: ignore[no-untyped-def]
    rows: list[ExternalDay], keys: tuple[str, ...], key_of, *, missing: bool = True
) -> list[FactorGroup]:
    """按因素分组的天数与日均；missing 时另给缺失组 NONE（缺失不当作 0）。"""
    acc: dict[str, list[ExternalDay]] = defaultdict(list)
    for r in rows:
        acc[key_of(r)].append(r)
    out = []
    for k in (*keys, "NONE") if missing else keys:
        g = acc.get(k, [])
        n = len(g)
        out.append(
            FactorGroup(
                key=k,
                days=n,
                avg_visits=round(sum(r.visits for r in g) / n, 1) if n else None,
                avg_revenue_fen=round(sum(r.revenue_fen for r in g) / n) if n else None,
            )
        )
    return out


async def report(session: AsyncSession, first: date, last: date) -> ExternalReport:
    await _check_range(session, first, last)
    store = current_store_id()
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    holidays = await txn.holidays_between(session, first, last)
    periods = list(
        await session.scalars(
            select(SchoolPeriod).where(
                SchoolPeriod.store_id == store,
                SchoolPeriod.start_day <= last,
                SchoolPeriod.end_day >= first,
            )
        )
    )
    weather = {
        w.day: _weather_out(w)
        for w in await session.scalars(
            select(WeatherDay).where(
                WeatherDay.store_id == store, WeatherDay.day >= first, WeatherDay.day <= last
            )
        )
    }
    visits: dict[date, int] = defaultdict(int)
    for s in await ses.stat_seats(session, first, last):
        visits[s.business_day] += 1
    revenue: dict[date, int] = {}
    chunk = first
    while chunk <= last:
        end = min(last, chunk + timedelta(days=TXN_CHUNK - 1))
        for d in (await txn.daily_report(session, chunk, end)).days:
            if d.business_day is not None:
                revenue[d.business_day] = d.revenue_fen
        chunk = end + timedelta(days=1)

    rows = []
    for d in days:
        sp = school_of(d, periods)
        rows.append(
            ExternalDay(
                day=d,
                open=await str_service.business_hours_on(session, d) is not None,
                day_type=day_type(d, holidays),  # type: ignore[arg-type]
                school_kind=sp.kind if sp else None,  # type: ignore[arg-type]
                school_name=sp.name if sp else None,
                weather=weather.get(d),
                visits=visits.get(d, 0),
                revenue_fen=revenue.get(d, 0),
            )
        )
    open_rows = [r for r in rows if r.open]
    return ExternalReport(
        start=first,
        end=last,
        open_days=len(open_rows),
        weather_days=sum(1 for r in open_rows if r.weather),
        school_days=sum(1 for r in open_rows if r.school_kind),
        by_day_type=_group(
            open_rows, ("WORKDAY", "WEEKEND", "HOLIDAY"), lambda r: r.day_type, missing=False
        ),
        by_school=_group(open_rows, SCHOOL_KINDS, lambda r: r.school_kind or "NONE"),
        by_weather=_group(
            open_rows, WEATHER_KINDS, lambda r: r.weather.kind if r.weather else "NONE"
        ),
        by_precipitation=_group(
            open_rows,
            ("YES", "NO"),
            lambda r: ("YES" if r.weather.precipitation else "NO") if r.weather else "NONE",
        ),
        days=rows,
    )
