"""前端埋点（DAT-02，S9a spec §5）：逐条校验、去重写入、按营业日汇总、过期清理。"""

import logging
import re
from datetime import UTC, date, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import delete, distinct, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.models import AnalyticsDaily, AnalyticsEvent
from app.dat.schemas import (
    EVENT_NAMES,
    AnalyticsOut,
    AnalyticsRow,
    DatSettings,
    TrackEventIn,
    TrackIn,
    TrackOut,
)
from app.plt.service import audit, config
from app.str import service as str_service

log = logging.getLogger(__name__)

SETTINGS_KEY = "dat.settings"
MAX_SKEW = timedelta(days=7)
MAX_PROPS = 8
MAX_VALUE = 64
MAX_RANGE_DAYS = 92
PROP_KEY = re.compile(r"^[a-z_]{1,32}$")
# 个人资料和自由文本（tracking.md §2）
FORBIDDEN_KEYS = frozenset(
    {"nickname", "name", "phone", "mobile", "avatar", "text", "q", "note", "openid", "unionid"}
)


async def get_settings(session: AsyncSession) -> DatSettings:
    value = await config.get(session, SETTINGS_KEY)
    return DatSettings.model_validate(value) if value else DatSettings()


async def check_range(session: AsyncSession, first: date, last: date) -> int:
    """导出、数据质量用的日期范围校验（dat.settings.range_max_days）；返回上限。"""
    limit = (await get_settings(session)).range_max_days
    if last < first or (last - first).days + 1 > limit:
        raise AppError(
            "DAT_RANGE",
            f"日期范围要从早到晚，最长 {limit} 天",
            details={"limit": limit},
        )
    return limit


async def put_settings(
    session: AsyncSession, data: DatSettings, *, actor: Principal
) -> DatSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="dat.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        DatSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


def _valid(raw: dict[str, object]) -> TrackEventIn | None:
    try:
        ev = TrackEventIn.model_validate(raw)
    except ValidationError:
        return None
    if ev.event_name not in EVENT_NAMES or len(ev.props) > MAX_PROPS:
        return None
    for k, v in ev.props.items():
        if not PROP_KEY.match(k) or k in FORBIDDEN_KEYS:
            return None
        if isinstance(v, str) and len(v) > MAX_VALUE:
            return None
    return ev


async def track(session: AsyncSession, data: TrackIn, *, principal: Principal | None) -> TrackOut:
    now = clock.now()
    day = await str_service.business_day(session, now)
    store = current_store_id()
    rows = []
    dropped = 0
    for raw in data.events:
        ev = _valid(raw)
        if ev is None:
            dropped += 1
            continue
        at = clock.ensure_utc(ev.occurred_at)
        skewed = abs(at - now) > MAX_SKEW
        rows.append(
            {
                "id": ev.id,
                "store_id": store,
                "event_name": ev.event_name,
                "occurred_at": now if skewed else at,
                "received_at": now,
                "business_day": day,
                "clock_skewed": skewed,
                "user_id": principal.user_id if principal else None,
                "client_id": ev.client_id,
                "app": ev.app,
                "page_id": ev.page_id,
                "entry": ev.entry,
                "props": ev.props,
                "app_version": ev.app_version,
            }
        )
    if rows:
        await session.execute(insert(AnalyticsEvent).values(rows).on_conflict_do_nothing())
    if dropped:
        log.info("埋点丢弃", extra={"count": dropped})
    return TrackOut(accepted=len(rows), dropped=dropped)


# ---------- 汇总与清理 ----------


def _group(day_col):  # type: ignore[no-untyped-def]
    return (
        day_col,
        AnalyticsEvent.app,
        AnalyticsEvent.event_name,
        func.coalesce(AnalyticsEvent.page_id, ""),
    )


async def _aggregate(session: AsyncSession, days: list[date]) -> list[tuple]:  # type: ignore[type-arg]
    if not days:
        return []
    cols = _group(AnalyticsEvent.business_day)
    rows = await session.execute(
        select(*cols, func.count(), func.count(distinct(AnalyticsEvent.client_id)))
        .where(
            AnalyticsEvent.store_id == current_store_id(),
            AnalyticsEvent.business_day.in_(days),
        )
        .group_by(*cols)
    )
    return list(rows.all())


async def rollup(session: AsyncSession) -> int:
    """把已结束、还没汇总过的营业日汇总进 analytics_daily；返回汇总的天数。"""
    store = current_store_id()
    today = await str_service.business_day(session)
    done = select(AnalyticsDaily.business_day).where(AnalyticsDaily.store_id == store)
    days = list(
        await session.scalars(
            select(AnalyticsEvent.business_day)
            .where(
                AnalyticsEvent.store_id == store,
                AnalyticsEvent.business_day < today,
                AnalyticsEvent.business_day.not_in(done),
            )
            .distinct()
        )
    )
    now = clock.now()
    for day, app, name, page, n, clients in await _aggregate(session, days):
        await session.execute(
            insert(AnalyticsDaily)
            .values(
                id=new_id(),
                store_id=store,
                business_day=day,
                app=app,
                event_name=name,
                page_id=page,
                events=n,
                clients=clients,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_analytics_daily",
                set_={"events": n, "clients": clients, "updated_at": now},
            )
        )
    return len(days)


async def purge(session: AsyncSession) -> int:
    """删除超过保留期、且已经汇总过的营业日的原始事件；返回删除条数。"""
    months = (await get_settings(session)).analytics_retention_months
    today = await str_service.business_day(session)
    cutoff = today - timedelta(days=months * 30)
    store = current_store_id()
    done = select(AnalyticsDaily.business_day).where(AnalyticsDaily.store_id == store)
    res = await session.execute(
        delete(AnalyticsEvent)
        .where(
            AnalyticsEvent.store_id == store,
            AnalyticsEvent.business_day < cutoff,
            AnalyticsEvent.business_day.in_(done),
        )
        .returning(AnalyticsEvent.id)
    )
    return len(res.all())


async def summary(session: AsyncSession, first: date, last: date) -> AnalyticsOut:
    """已汇总的营业日读汇总表，其余（今天、还没汇总的）读原始表。"""
    if last < first or (last - first).days + 1 > MAX_RANGE_DAYS:
        raise AppError("DAT_RANGE", f"日期范围要从早到晚，最长 {MAX_RANGE_DAYS} 天")
    store = current_store_id()
    daily = list(
        await session.scalars(
            select(AnalyticsDaily).where(
                AnalyticsDaily.store_id == store,
                AnalyticsDaily.business_day.between(first, last),
            )
        )
    )
    rolled = {d.business_day for d in daily}
    all_days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    raw = await _aggregate(session, [d for d in all_days if d not in rolled])
    acc: dict[tuple[str, str, str], list[int]] = {}
    for d in daily:
        a = acc.setdefault((d.app, d.event_name, d.page_id), [0, 0])
        a[0] += d.events
        a[1] += d.clients  # 跨天的设备数按天相加（不去重），界面上注明
    for _day, app, name, page, n, clients in raw:
        a = acc.setdefault((app, name, page), [0, 0])
        a[0] += n
        a[1] += clients
    rows = [
        AnalyticsRow(app=k[0], event_name=k[1], page_id=k[2], events=v[0], clients=v[1])
        for k, v in sorted(acc.items(), key=lambda kv: -kv[1][0])
    ]
    return AnalyticsOut(start=first, end=last, rows=rows, total_events=sum(r.events for r in rows))
