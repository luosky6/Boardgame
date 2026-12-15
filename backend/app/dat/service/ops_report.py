"""运营报表（DAT-08，S13a spec §3）：数字都通过其他模块的只读统计接口取，DAT 不读别人的表。"""

from collections import defaultdict
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.dat.schemas import (
    ExceptionRow,
    OpsReport,
    PartyBlock,
    Ratio,
    RentalBlock,
    ReservationBlock,
    TicketRow,
    UnmetBlock,
)
from app.gam import service as gam
from app.ops import service as ops
from app.rsv import service as rsv
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn


def ratio(num: int, den: int) -> Ratio:
    return Ratio(numerator=num, denominator=den, value=round(num / den, 4) if den else None)


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


async def check_range(session: AsyncSession, first: date, last: date) -> None:
    """营业报表、渠道、总览的日期范围：上限由 txn.settings 决定（经 txn 公开 service 读取）。"""
    limit = await txn.report_max_days(session)
    if last < first or (last - first).days + 1 > limit:
        raise AppError(
            "DAT_RANGE",
            f"日期范围要从早到晚，最长 {limit} 天",
            details={"limit": limit},
        )


async def ops_report(session: AsyncSession, first: date, last: date) -> OpsReport:
    await check_range(session, first, last)
    t0, t1 = await str_service.day_bounds(session, first, last)

    # 工单
    by_type: dict[str, list[ops.TicketStat]] = defaultdict(list)
    for t in await ops.stat_tickets(session, t0, t1):
        by_type[t.type].append(t)
    tickets = []
    for typ, rows in sorted(by_type.items()):
        waits = [(t.claimed_at - t.created_at).total_seconds() / 60 for t in rows if t.claimed_at]
        handles = [
            (t.done_at - t.claimed_at).total_seconds() / 60
            for t in rows
            if t.status == "DONE" and t.done_at and t.claimed_at
        ]
        tickets.append(
            TicketRow(
                type=typ,
                created=len(rows),
                done=sum(1 for t in rows if t.status == "DONE"),
                cancelled=sum(1 for t in rows if t.status == "CANCELLED"),
                wait_minutes=_avg(waits),
                wait_n=len(waits),
                handle_minutes=_avg(handles),
                handle_n=len(handles),
            )
        )

    # 异常
    exc: dict[str, list[str]] = defaultdict(list)
    for e in await ops.stat_exceptions(session, t0, t1):
        exc[e.type].append(e.status)
    exceptions = [
        ExceptionRow(
            type=typ,
            opened=len(st),
            resolved=st.count("RESOLVED"),
            dismissed=st.count("DISMISSED"),
            still_open=st.count("OPEN"),
        )
        for typ, st in sorted(exc.items())
    ]

    # 预约：有效 = 不含已取消
    rs = await rsv.stat_reservations(session, t0, t1)
    cancelled = sum(1 for r in rs if r.status == "CANCELLED")
    arrived = sum(1 for r in rs if r.status == "ARRIVED")
    valid = len(rs) - cancelled
    reservations = ReservationBlock(
        valid=valid,
        arrived=arrived,
        no_show=sum(1 for r in rs if r.status == "NO_SHOW"),
        cancelled=cancelled,
        arrival_rate=ratio(arrived, valid),
    )

    # 拼团：成团 = 现为已成团或已结束
    ps = await rsv.stat_parties(session, t0, t1)
    formed = [p for p in ps if p.status in ("CONFIRMED", "COMPLETED")]
    p_arrived = sum(1 for p in formed if p.arrived)
    parties = PartyBlock(
        created=len(ps),
        formed=len(formed),
        arrived=p_arrived,
        cancelled=sum(1 for p in ps if p.status == "CANCELLED"),
        form_rate=ratio(len(formed), len(ps)),
        arrival_rate=ratio(p_arrived, len(formed)),
    )

    # 未满足需求：登记数 ÷（登记数 + 人次）；人次口径同日报（营业日内开始、未被移除）
    unmet = await ops.unmet_counts(session, first, last)
    seats = await ses.stat_seats(session, first, last, (t0, t1))
    visits = sum(1 for s in seats if first <= s.business_day <= last)
    total = sum(unmet.values())

    r = await gam.rental_stats(session, t0, t1)
    return OpsReport(
        start=first,
        end=last,
        tickets=tickets,
        exceptions=exceptions,
        reservations=reservations,
        parties=parties,
        unmet=UnmetBlock(
            by_kind=unmet, total=total, visits=visits, rate=ratio(total, total + visits)
        ),
        rentals=RentalBlock(
            rented=r.rented, returned=r.returned, lost=r.lost, overdue_now=r.overdue_now
        ),
    )
