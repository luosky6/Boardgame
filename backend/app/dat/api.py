"""DAT 接口（S9a spec §6）：报表只读；埋点上报可选登录、靠事件 id 去重，不要求幂等键。"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.auth import OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.dat.schemas import AnalyticsOut, Live, MetricDef, Overview, TrackIn, TrackOut
from app.dat.service import definitions, overview, tracking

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
