"""店铺状况（DAT-07，S9a spec §4）：实时计算，所有数字通过其他模块的只读接口取。"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import AppError
from app.dat.schemas import (
    CurvePoint,
    DayCount,
    Games,
    IdleCopy,
    Live,
    LiveTable,
    Money,
    Overview,
    Period,
    Quality,
    TitleRow,
    Traffic,
)
from app.dat.service import calc
from app.gam import service as gam
from app.mbr import service as mbr
from app.ops import service as ops
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn

MAX_DAYS = txn.REPORT_MAX_DAYS
IDLE_DAYS = (7, 30, 90)
TOP_N = 10
IDLE_LIST = 50


# ---------- 实时 ----------


async def live(session: AsyncSession) -> Live:
    board = await ses.board(session)
    tables = []
    for t in board.tables:
        if t.service_status == "MAINTENANCE":
            state = "MAINTENANCE"
        elif t.session_id is None:
            state = "FREE"
        elif any(s.status == "QUOTED" for s in t.seats):
            state = "CHECKOUT"
        else:
            state = "BUSY"
        tables.append(
            LiveTable(
                table_id=t.table_id,
                code=t.code,
                capacity=t.capacity,
                state=state,  # type: ignore[arg-type]
                players=len(t.seats),
            )
        )
    counts = await ops.live_counts(session)
    return Live(
        server_time=board.server_time,
        tables=tables,
        by_state=dict(Counter(t.state for t in tables)),
        live_billing=sum(t.players for t in tables),
        live_tickets=counts.tickets_open + counts.tickets_in_progress,
        tickets_open=counts.tickets_open,
        tickets_in_progress=counts.tickets_in_progress,
        live_exceptions=counts.exceptions_open,
        live_reshelve=await gam.to_reshelve_count(session),
    )


# ---------- 区间 ----------


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


async def _money(session: AsyncSession, first: date, last: date) -> Money:
    rep = await txn.daily_report(session, first, last)
    t = rep.total
    return Money(
        report=t,
        discounts=t.member_discount_fen
        + t.promotion_discount_fen
        + t.wallet_discount_fen
        + t.adjustment_fen
        + t.wallet_bonus_fen
        + t.voucher_diff_fen,
        topup=t.topup_principal_fen,
        debt_outstanding=rep.debt_outstanding_fen,
        wallet_balance=rep.wallet_principal_fen,
        revenue_hourly=await txn.hourly_revenue(session, first) if first == last else None,
    )


async def _period(
    session: AsyncSession, first: date, last: date, idle_days: int, now: datetime
) -> Period:
    t0, t1 = await str_service.day_bounds(session, first, last)
    days = _days(first, last)

    # 营业时段（不营业的日子没有窗口）和可营业的桌
    windows: list[calc.Interval] = []
    for d in days:
        h = await str_service.business_hours_on(session, d)
        if h:
            windows.append(h)
    tables = [t for t in await str_service.list_tables(session) if t.service_status == "IN_SERVICE"]
    capacity = sum(t.capacity for t in tables)
    open_seconds = calc.total_seconds(windows)

    # 玩家：人次等按营业日；利用率、曲线、同时人数按与时间窗相交的计时时段（含跨营业日的）
    all_seats = await ses.stat_seats(session, first, last, (t0, t1))
    seats = [s for s in all_seats if first <= s.business_day <= last]
    intervals = [(s.started_at, s.end_at or now) for s in seats]
    spans = [(max(s.started_at, t0), min(s.end_at or now, t1)) for s in all_seats]
    durations = [max(0.0, (b - a).total_seconds() / 60) for a, b in intervals]
    bound = [s for s in seats if s.user_ids]
    users = {u for s in bound for u in s.user_ids}
    firsts = await ses.first_bound_days(session, list(users))
    redeemed = await mbr.redeemed_seat_ids(session, [s.id for s in bound])

    # 桌位会话（截到时间窗内）
    sessions = await ses.stat_table_sessions(session, t0, t1)
    sess_spans = [(max(x.locked_at, t0), min(x.released_at or now, t1)) for x in sessions]

    by_day = Counter(s.business_day for s in seats)
    curve = None
    if first == last:
        window = windows[0] if windows else (t0, t1)
        curve = [
            CurvePoint(at=a, value=v)
            for a, v in calc.curve([(s.started_at, s.end_at or now) for s in all_seats], window)
            if a <= now  # 不画未来
        ]

    traffic = Traffic(
        visits=len(seats),
        customers=len(users),
        bind_rate=calc.ratio(len(bound), len(seats)),
        new_customers=sum(1 for u in users if first <= firsts.get(u, first) <= last),
        member_share=calc.ratio(len(redeemed), len(bound)),
        stay_avg_minutes=calc.mean(durations),
        stay_median_minutes=calc.median(durations),
        open_hours=round(open_seconds * len(tables) / 3600, 2),
        table_util=calc.ratio(
            calc.clipped_seconds(sess_spans, windows), open_seconds * len(tables)
        ),
        seat_util=calc.ratio(calc.clipped_seconds(spans, windows), open_seconds * capacity),
        avg_concurrent=calc.ratio(calc.total_seconds(spans), calc.total_seconds(sess_spans)),
        curve=curve,
        daily_visits=[DayCount(day=d, count=by_day.get(d, 0)) for d in days],
    )

    # 桌游
    placements = await gam.stat_placements(session, t0, t1)
    copies = await gam.available_copies(session)
    hours: dict[object, float] = defaultdict(float)
    for p in placements:
        hours[p.title_id] += ((p.ended_at or now) - p.placed_at).total_seconds() / 3600
    counts = Counter(p.title_id for p in placements)
    names = await gam.title_names(session, list(counts))
    top = [
        TitleRow(
            title_id=tid,
            name=names.get(tid, "（已删除）"),
            placements=n,
            hours=round(hours[tid], 1),
        )
        for tid, n in sorted(counts.items(), key=lambda kv: (-kv[1], -hours[kv[0]]))[:TOP_N]
    ]
    since = t1 - timedelta(days=idle_days)
    last_at = await gam.last_placed_at(session, [c.copy_id for c in copies], t1)
    idle = [c for c in copies if not (last_at.get(c.copy_id) and last_at[c.copy_id] >= since)]
    reshelve = await ops.reshelve_minutes(session, t0, t1)
    covered = await gam.sessions_with_placements(session, [x.id for x in sessions])

    return Period(
        start=first,
        end=last,
        money=await _money(session, first, last),
        traffic=traffic,
        games=Games(
            placements=len(placements),
            available_copies=len(copies),
            turnover=calc.ratio(len(placements), len(copies)),
            top_titles=top,
            idle_days=idle_days,
            idle_count=len(idle),
            idle_copies=[
                IdleCopy(
                    copy_id=c.copy_id,
                    code=c.code,
                    title_name=c.title_name,
                    last_placed_at=last_at.get(c.copy_id),
                )
                for c in idle[:IDLE_LIST]
            ],
            reshelve_avg_minutes=calc.mean(reshelve),
        ),
        quality=Quality(
            correction_rate=calc.ratio(sum(1 for s in seats if s.corrected), len(seats)),
            provisional_seats=sum(1 for s in seats if s.end_at is None),
            placement_coverage=calc.ratio(len(covered), len(sessions)),
            table_sessions=len(sessions),
        ),
    )


async def overview(session: AsyncSession, first: date, last: date, idle_days: int = 30) -> Overview:
    if last < first or (last - first).days + 1 > MAX_DAYS:
        raise AppError("DAT_RANGE", f"日期范围要从早到晚，最长 {MAX_DAYS} 天")
    if idle_days not in IDLE_DAYS:
        raise AppError("DAT_IDLE_DAYS", "未上桌天数只能是 7、30、90")
    n = (last - first).days + 1
    now = clock.now()
    return Overview(
        current=await _period(session, first, last, idle_days, now),
        previous=await _period(
            session, first - timedelta(days=n), first - timedelta(days=1), idle_days, now
        ),
    )
