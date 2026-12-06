"""DAT 接口（S9a spec §6）：报表只读；埋点上报可选登录、靠事件 id 去重，不要求幂等键。"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.dat.schemas import (
    AnalyticsOut,
    BackupsOut,
    DatSettings,
    ExportKind,
    IgnoreIn,
    IssueStatus,
    Live,
    MetricDef,
    Overview,
    PersonalStats,
    QualityDaily,
    QualityIssueOut,
    QualityKind,
    ReportBrief,
    ReportOut,
    TrackIn,
    TrackOut,
)
from app.dat.service import backups, definitions, exports, overview, personal, quality, tracking

router = APIRouter(prefix="/api/v1/dat", tags=["dat"])

Reporter = Annotated[Principal, require_permission("dat.report.view")]
Exporter = Annotated[Principal, require_permission("dat.export")]
Configurer = Annotated[Principal, require_permission("plt.config.manage")]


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


# ---------- 数据质量、导出、备份（S9c） ----------


@router.get("/quality/daily")
async def quality_daily(session: DbSession, _: Reporter, start: date, end: date) -> QualityDaily:
    return await quality.daily(session, start, end)


@router.get("/quality/issues")
async def quality_issues(
    session: DbSession,
    _: Reporter,
    status: IssueStatus | None = None,
    kind: QualityKind | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before_id: uuid.UUID | None = None,
) -> list[QualityIssueOut]:
    return await quality.list_issues(
        session, status=status, kind=kind, limit=limit, before_id=before_id
    )


@router.post("/quality/issues/{issue_id}/ignore")
async def quality_ignore(
    session: DbSession, actor: Reporter, issue_id: uuid.UUID, body: IgnoreIn
) -> QualityIssueOut:
    return await quality.ignore(session, issue_id, body.reason, actor=actor)


@router.get("/settings")
async def get_settings(session: DbSession, _: Reporter) -> DatSettings:
    return await tracking.get_settings(session)


@router.put("/settings")
async def put_settings(session: DbSession, actor: Configurer, body: DatSettings) -> DatSettings:
    return await tracking.put_settings(session, body, actor=actor)


@router.get(
    "/exports/{kind}",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
async def export(
    session: DbSession, actor: Exporter, kind: ExportKind, start: date, end: date
) -> Response:
    text, _rows = await exports.export(session, kind, start, end, actor=actor)
    name = f"{kind}-{start.isoformat()}-{end.isoformat()}.csv"
    return Response(
        content=text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/backups")
async def list_backups(session: DbSession, _: Exporter) -> BackupsOut:
    st = await tracking.get_settings(session)
    return BackupsOut(
        configured=backups.backup_dir() is not None,
        files=backups.list_backups(),
        stale_hours=st.backup_stale_hours,
    )
