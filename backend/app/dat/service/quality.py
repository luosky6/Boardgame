"""数据质量（DAT-05，S9c spec §3）：每日覆盖率实时计算；质量问题由定时扫描生成，幂等、自动恢复。

说明（detail）里只放 ID 和数字，不放个人资料（硬性规则 9）。
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.models import (
    ISSUE_IGNORED,
    ISSUE_OPEN,
    ISSUE_RESOLVED,
    AnalyticsEvent,
    QualityIssue,
)
from app.dat.schemas import QualityDaily, QualityDay, QualityIssueOut, ScanOut
from app.dat.service import calc
from app.dat.service.backups import backup_dir, list_backups
from app.dat.service.tracking import get_settings
from app.gam import service as gam
from app.plt.service import audit
from app.plt.service import stats as plt_stats
from app.ses import service as ses
from app.str import service as str_service

MAX_DAYS = 31
SCAN_DAYS = 7
MIN_TRACK_EVENTS = 20


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


async def _track_counts(
    session: AsyncSession, first: date, last: date
) -> dict[date, tuple[int, int]]:
    """每个营业日的埋点条数和时钟偏差条数（读本模块的原始表）。"""
    rows = await session.execute(
        select(
            AnalyticsEvent.business_day,
            func.count(),
            func.count().filter(AnalyticsEvent.clock_skewed.is_(True)),
        )
        .where(
            AnalyticsEvent.store_id == current_store_id(),
            AnalyticsEvent.business_day.between(first, last),
        )
        .group_by(AnalyticsEvent.business_day)
    )
    return {d: (n, k) for d, n, k in rows.all()}


# ---------- 每日覆盖率 ----------


async def daily(session: AsyncSession, first: date, last: date) -> QualityDaily:
    if last < first or (last - first).days + 1 > MAX_DAYS:
        raise AppError("DAT_RANGE", f"日期范围要从早到晚，最长 {MAX_DAYS} 天")
    days = _days(first, last)
    seats = await ses.stat_seats(session, first, last)
    by_day: dict[date, list] = defaultdict(list)  # type: ignore[type-arg]
    for s in seats:
        by_day[s.business_day].append(s)

    # 桌位会话按开台时刻归入营业日
    t0, t1 = await str_service.day_bounds(session, first, last)
    bounds = [(d, *(await str_service.day_bounds(session, d))) for d in days]
    sess_by_day: dict[date, list[uuid.UUID]] = defaultdict(list)
    for x in await ses.stat_table_sessions(session, t0, t1):
        for d, a, b in bounds:
            if a <= x.locked_at < b:
                sess_by_day[d].append(x.id)
                break
    covered = await gam.sessions_with_placements(
        session, [i for ids in sess_by_day.values() for i in ids]
    )
    track = await _track_counts(session, first, last)
    issues = Counter(
        await session.scalars(
            select(QualityIssue.business_day).where(
                QualityIssue.store_id == current_store_id(),
                QualityIssue.status == ISSUE_OPEN,
                QualityIssue.business_day.between(first, last),
            )
        )
    )

    out = []
    for d in days:
        ss = by_day.get(d, [])
        sids = sess_by_day.get(d, [])
        n, skewed = track.get(d, (0, 0))
        out.append(
            QualityDay(
                day=d,
                seats=len(ss),
                bind_rate=calc.ratio(sum(1 for s in ss if s.user_ids), len(ss)),
                correction_rate=calc.ratio(sum(1 for s in ss if s.corrected), len(ss)),
                open_seats=sum(1 for s in ss if s.end_at is None),
                table_sessions=len(sids),
                placement_coverage=calc.ratio(sum(1 for i in sids if i in covered), len(sids)),
                track_events=n,
                skew_rate=calc.ratio(skewed, n),
                open_issues=issues.get(d, 0),
            )
        )
    return QualityDaily(start=first, end=last, days=out)


# ---------- 扫描 ----------


@dataclass(frozen=True)
class Found:
    kind: str
    ref_type: str
    ref_id: str
    business_day: date | None
    detail: dict[str, object]


async def _find(session: AsyncSession, now: datetime) -> tuple[list[Found], date]:
    st = await get_settings(session)
    today = await str_service.business_day(session, now)
    first = today - timedelta(days=SCAN_DAYS - 1)
    t0, _ = await str_service.day_bounds(session, first)
    found: list[Found] = []

    # 玩家：本窗口内的，以及更早开始、到窗口内还没结束的
    for s in await ses.stat_seats(session, first, today, (t0, now)):
        minutes = round(((s.end_at or now) - s.started_at).total_seconds() / 60)
        if minutes > st.long_seat_hours * 60:
            found.append(
                Found("LONG_SEAT", "seat", str(s.id), s.business_day, {"minutes": minutes})
            )
        if s.end_at is None and s.business_day < today:
            found.append(Found("OPEN_PAST_DAY", "seat", str(s.id), s.business_day, {}))

    for e in await plt_stats.failed_events(session):
        found.append(
            Found(
                "EVENT_FAILED",
                "event",
                str(e.id),
                None,
                {"event_type": e.event_type, "attempts": e.attempts},
            )
        )
    for j in await plt_stats.failing_jobs(session):
        found.append(Found("JOB_FAILING", "job", j.name, None, {}))

    for d, (n, skewed) in (await _track_counts(session, first, today)).items():
        if n >= MIN_TRACK_EVENTS and skewed / n > st.skew_alert_ratio:
            found.append(
                Found("TRACK_SKEW", "day", d.isoformat(), d, {"events": n, "skewed": skewed})
            )

    if backup_dir() is not None:
        files = list_backups()
        latest = files[0].modified_at if files else None
        if latest is None or now - latest > timedelta(hours=st.backup_stale_hours):
            found.append(
                Found(
                    "BACKUP_STALE",
                    "backup",
                    "latest",
                    None,
                    {"latest": latest.isoformat() if latest else None},
                )
            )
    return found, first


async def scan(session: AsyncSession) -> ScanOut:
    """生成和更新质量问题：新的打开、已解决的再出现时重新打开、条件消失的自动恢复。

    只自动恢复扫描范围内的问题（营业日在最近 7 天内，或不按营业日的种类）；更早的保持原状。
    """
    now = clock.now()
    store = current_store_id()
    found, first = await _find(session, now)
    keys = {(f.kind, f.ref_id) for f in found}
    existing = {
        (r.kind, r.ref_id): r
        for r in await session.scalars(
            select(QualityIssue).where(
                QualityIssue.store_id == store,
                QualityIssue.status.in_([ISSUE_OPEN, ISSUE_RESOLVED, ISSUE_IGNORED]),
            )
        )
    }
    opened = resolved = 0
    for f in found:
        row = existing.get((f.kind, f.ref_id))
        if row is None:
            session.add(
                QualityIssue(
                    id=new_id(),
                    store_id=store,
                    kind=f.kind,
                    ref_type=f.ref_type,
                    ref_id=f.ref_id,
                    business_day=f.business_day,
                    detail=f.detail,
                    status=ISSUE_OPEN,
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
            opened += 1
            continue
        row.last_seen_at, row.detail = now, f.detail
        if row.status == ISSUE_RESOLVED:
            row.status, row.resolved_at = ISSUE_OPEN, None
            opened += 1
    for key, row in existing.items():
        in_scope = row.business_day is None or row.business_day >= first
        if row.status == ISSUE_OPEN and key not in keys and in_scope:
            row.status, row.resolved_at = ISSUE_RESOLVED, now
            resolved += 1
    await session.flush()
    return ScanOut(opened=opened, resolved=resolved)


# ---------- 列表与忽略 ----------


async def list_issues(
    session: AsyncSession,
    *,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 50,
    before_id: uuid.UUID | None = None,
) -> list[QualityIssueOut]:
    q = select(QualityIssue).where(QualityIssue.store_id == current_store_id())
    if status:
        q = q.where(QualityIssue.status == status)
    if kind:
        q = q.where(QualityIssue.kind == kind)
    if before_id:
        cursor = await session.get(QualityIssue, before_id)
        if cursor is not None:
            q = q.where(
                (QualityIssue.first_seen_at < cursor.first_seen_at)
                | (
                    (QualityIssue.first_seen_at == cursor.first_seen_at)
                    & (QualityIssue.id < cursor.id)
                )
            )
    q = q.order_by(QualityIssue.first_seen_at.desc(), QualityIssue.id.desc())
    rows = await session.scalars(q.limit(min(max(limit, 1), 200)))
    return [QualityIssueOut.model_validate(r) for r in rows]


async def ignore(
    session: AsyncSession, issue_id: uuid.UUID, reason: str, *, actor: Principal
) -> QualityIssueOut:
    row = await session.get(QualityIssue, issue_id, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("DAT_ISSUE_NOT_FOUND", "质量问题不存在")
    if row.status != ISSUE_OPEN:
        raise Conflict("DAT_ISSUE_NOT_OPEN", "只有未处理的问题可以忽略")
    row.status, row.resolved_at, row.ignore_reason = ISSUE_IGNORED, clock.now(), reason
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.quality.ignore",
        target_type="quality_issue",
        target_id=row.id,
        reason=reason,
        after={"kind": row.kind, "ref_id": row.ref_id},
    )
    return QualityIssueOut.model_validate(row)
