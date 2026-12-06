"""DAT 接口（S9a spec §6）：报表只读；埋点上报可选登录、靠事件 id 去重，不要求幂等键。"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.dat.schemas import (
    AnalyticsOut,
    Live,
    MetricDef,
    Overview,
    PersonalStats,
    ReportBrief,
    ReportOut,
    TrackIn,
    TrackOut,
)
from app.dat.service import definitions, overview, personal, tracking

router = APIRouter(prefix="/api/v1/dat", tags=["dat"])

Reporter = Annotated[Principal, require_permission("dat.report.view")]


@router.get("/metrics")
async def list_metrics(session: DbSession, _: Reporter) -> list[MetricDef]:
    return await definitions.list_definitions(session)


@router.get("/overview/live")
async def overview_live(session: DbSession, _: Reporter) -> Live:
    return await overview.live(session)


@router.get("/overview")
async def overview_range(
    session: DbSession,
    _: Reporter,
    start: date,
    end: date,
    idle_days: Annotated[int, Query()] = 30,
) -> Overview:
    return await overview.overview(session, start, end, idle_days)


@router.post("/track")
async def track(session: DbSession, principal: OptionalPrincipal, body: TrackIn) -> TrackOut:
    return await tracking.track(session, body, principal=principal)


@router.get("/analytics")
async def analytics(session: DbSession, _: Reporter, start: date, end: date) -> AnalyticsOut:
    return await tracking.summary(session, start, end)


# ---------- 个人数据（S9b）：只用登录身份，不接受 user_id ----------


def _me(principal: Principal):  # type: ignore[no-untyped-def]
    if principal.user_id is None:
        raise Forbidden("DAT_CUSTOMER_ONLY", "只有顾客账号有个人数据")
    return principal.user_id


@router.get("/me/stats")
async def my_stats(session: DbSession, principal: CurrentPrincipal) -> PersonalStats:
    return await personal.my_stats(session, _me(principal))


@router.get("/me/reports")
async def my_reports(session: DbSession, principal: CurrentPrincipal) -> list[ReportBrief]:
    return await personal.list_reports(session, _me(principal))


@router.get("/me/reports/{period}")
async def my_report(session: DbSession, principal: CurrentPrincipal, period: str) -> ReportOut:
    return await personal.get_report(session, _me(principal), period)
