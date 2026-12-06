"""顾客个人数据与报告（DAT-11，S9b spec §3、§4）。

只用本人当前绑定的玩家；同伴只显示开启了可见的人。
"""

import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.models import PersonalReport
from app.dat.schemas import (
    Companion,
    CompanionRaw,
    MechanicCount,
    MonthPoint,
    PersonalStats,
    PlayedTitle,
    ReportBrief,
    ReportOut,
    SlotCount,
)
from app.gam import service as gam
from app.iam import service as iam
from app.ses import service as ses
from app.str import service as str_service

TOP_COMPANIONS = 10
TOP_MECHANICS = 5


def slot_of(hour: int) -> str:
    if 6 <= hour < 12:
        return "MORNING"
    if 12 <= hour < 18:
        return "AFTERNOON"
    if hour >= 18:
        return "EVENING"
    return "NIGHT"


def _overlaps(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> bool:
    return a0 < b1 and b0 < a1


def month_keys(last: date, n: int = 12) -> list[str]:
    """截至 last 所在月的最近 n 个月（YYYY-MM，从早到晚）。"""
    y, m = last.year, last.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


async def compute(
    session: AsyncSession,
    user_id: uuid.UUID,
    first: date | None = None,
    last: date | None = None,
    *,
    months: list[str] | None = None,
) -> tuple[PersonalStats, list[CompanionRaw]]:
    """[first, last] 营业日内的统计（都为空 = 全部）；同伴另行返回原始 (user_id, 次数)。"""
    now = clock.now()
    tz = ZoneInfo((await str_service.get_store(session)).timezone)
    seats = await ses.user_seats(session, user_id, first, last)
    spans = {s.seat_id: (s.started_at, s.end_at or now) for s in seats}
    minutes = {k: max(0.0, (b - a).total_seconds() / 60) for k, (a, b) in spans.items()}

    # 时长与到店
    by_month: dict[str, list[float]] = defaultdict(list)
    for s in seats:
        by_month[s.business_day.strftime("%Y-%m")].append(minutes[s.seat_id])
    slots = Counter()
    for s in seats:
        local = s.started_at.astimezone(tz)
        slots[(local.weekday(), slot_of(local.hour))] += 1
    slot_rows = [SlotCount(weekday=w, slot=k, count=n) for (w, k), n in sorted(slots.items())]  # type: ignore[arg-type]
    top = max(slot_rows, key=lambda r: (r.count, -r.weekday), default=None)

    # 桌游：同一桌位会话上、与本人计时时段重叠的在桌记录
    sessions = list({s.table_session_id for s in seats})
    placements = await gam.placements_for_sessions(session, sessions)
    by_session: dict[uuid.UUID, list] = defaultdict(list)  # type: ignore[type-arg]
    for p in placements:
        by_session[p.table_session_id].append(p)
    played: Counter[uuid.UUID] = Counter()
    last_day: dict[uuid.UUID, date] = {}
    for s in seats:
        a, b = spans[s.seat_id]
        hit = {
            p.title_id
            for p in by_session[s.table_session_id]
            if _overlaps(a, b, p.placed_at, p.ended_at or now)
        }
        for tid in hit:
            played[tid] += 1
            last_day[tid] = max(last_day.get(tid, s.business_day), s.business_day)
    profiles = await gam.title_profiles(session, list(played))
    mech: Counter[str] = Counter()
    diffs: list[int] = []
    for tid, n in played.items():
        prof = profiles.get(tid)
        if prof:
            for m in prof.mechanics:
                mech[m] += n
            diffs += [prof.difficulty] * n

    # 同伴：同一桌位会话、计时时段重叠的其他用户，按共同会话数
    shared: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    mine_by_session: dict[uuid.UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
    for s in seats:
        mine_by_session[s.table_session_id].append(spans[s.seat_id])
    for o in await ses.session_bindings(session, sessions):
        if o.user_id == user_id:
            continue
        o_span = (o.started_at, o.end_at or now)
        if any(_overlaps(*m, *o_span) for m in mine_by_session[o.table_session_id]):
            shared[o.user_id].add(o.table_session_id)
    raw = [
        CompanionRaw(user_id=u, times=len(ss))
        for u, ss in sorted(shared.items(), key=lambda kv: (-len(kv[1]), str(kv[0])))
    ]

    stats = PersonalStats(
        first=first,
        last=last,
        total_minutes=round(sum(minutes.values())),
        visits=len(seats),
        visit_days=len({s.business_day for s in seats}),
        first_visit=min((s.business_day for s in seats), default=None),
        playing_now=any(s.end_at is None for s in seats),
        months=[
            MonthPoint(month=k, minutes=round(sum(v)), visits=len(v))
            for k in (months or [])
            for v in [by_month.get(k, [])]
        ],
        top_slot=top,
        slots=slot_rows,
        titles=[
            PlayedTitle(
                title_id=tid,
                name=profiles[tid].name if tid in profiles else "（已删除）",
                times=n,
                last_day=last_day[tid],
            )
            for tid, n in sorted(played.items(), key=lambda kv: (-kv[1], str(kv[0])))
        ],
        mechanics=[MechanicCount(name=k, count=n) for k, n in mech.most_common(TOP_MECHANICS)],
        avg_difficulty=round(sum(diffs) / len(diffs), 1) if diffs else None,
        companions=[],
    )
    return stats, raw


async def _resolve(session: AsyncSession, raw: list[CompanionRaw]) -> list[Companion]:
    """按当前的可见设置过滤，取当前昵称（privacy §2）。"""
    visible = await iam.companion_profiles(session, [r.user_id for r in raw])
    out = []
    for r in raw:
        p = visible.get(r.user_id)
        if p:
            name = p.nickname or "玩家"
            out.append(Companion(nickname=name, avatar_url=p.avatar_url, times=r.times))
        if len(out) >= TOP_COMPANIONS:
            break
    return out


async def my_stats(session: AsyncSession, user_id: uuid.UUID) -> PersonalStats:
    today = await str_service.business_day(session)
    stats, raw = await compute(session, user_id, months=month_keys(today))
    stats.companions = await _resolve(session, raw)
    return stats


# ---------- 报告 ----------


def month_bounds(period: str) -> tuple[date, date]:
    y, m = (int(x) for x in period.split("-"))
    first = date(y, m, 1)
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return first, nxt - timedelta(days=1)


async def _generate(session: AsyncSession, user_id: uuid.UUID, period: str, kind: str) -> bool:
    if kind == "MONTH":
        first, last = month_bounds(period)
        months: list[str] = []
    else:
        y = int(period)
        first, last = date(y, 1, 1), date(y, 12, 31)
        months = [f"{y:04d}-{m:02d}" for m in range(1, 13)]
    stats, raw = await compute(session, user_id, first, last, months=months)
    visible = await iam.companion_profiles(session, [r.user_id for r in raw])
    content = stats.model_dump(mode="json") | {
        "companion_raw": [r.model_dump(mode="json") for r in raw if r.user_id in visible]
    }
    res = await session.execute(
        insert(PersonalReport)
        .values(
            id=new_id(),
            store_id=current_store_id(),
            user_id=user_id,
            period=period,
            kind=kind,
            content=content,
            generated_at=clock.now(),
        )
        .on_conflict_do_nothing(constraint="uq_personal_report_period")
        .returning(PersonalReport.id)
    )
    return res.first() is not None


async def generate_due(session: AsyncSession) -> int:
    """上个自然月的月报；上一年的年报。已有的跳过；返回新生成的份数。"""
    today = await str_service.business_day(session)
    last_month_end = today.replace(day=1) - timedelta(days=1)
    month = last_month_end.strftime("%Y-%m")
    jobs = [(month, "MONTH", *month_bounds(month))]
    if today.month == 1:  # 1 月补上一年的年报
        y = today.year - 1
        jobs.append((str(y), "YEAR", date(y, 1, 1), date(y, 12, 31)))
    made = 0
    for period, kind, first, last in jobs:
        users = await ses.users_with_seats(session, first, last)
        done = set(
            await session.scalars(
                select(PersonalReport.user_id).where(
                    PersonalReport.store_id == current_store_id(), PersonalReport.period == period
                )
            )
        )
        gone = await iam.deleted_user_ids(session, users)
        for u in users:
            if u not in done and u not in gone and await _generate(session, u, period, kind):
                made += 1
    return made


async def list_reports(session: AsyncSession, user_id: uuid.UUID) -> list[ReportBrief]:
    rows = await session.execute(
        select(PersonalReport.period, PersonalReport.kind, PersonalReport.generated_at)
        .where(PersonalReport.user_id == user_id)
        .order_by(PersonalReport.period.desc())
    )
    return [ReportBrief(period=p, kind=k, generated_at=g) for p, k, g in rows.all()]  # type: ignore[arg-type]


async def get_report(session: AsyncSession, user_id: uuid.UUID, period: str) -> ReportOut:
    row = (
        await session.execute(
            select(PersonalReport).where(
                PersonalReport.user_id == user_id, PersonalReport.period == period
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("DAT_REPORT_NOT_FOUND", "没有这一期的报告")
    content = dict(row.content)
    raw = [CompanionRaw.model_validate(r) for r in content.pop("companion_raw", [])]
    stats = PersonalStats.model_validate(content)
    stats.companions = await _resolve(session, raw)
    return ReportOut(
        period=row.period,
        kind=row.kind,  # type: ignore[arg-type]
        generated_at=row.generated_at,
        stats=stats,
    )


async def delete_reports(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(PersonalReport).where(PersonalReport.user_id == user_id))
