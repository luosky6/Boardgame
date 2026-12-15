"""DAT 接口（S9a spec §6）：报表只读；埋点上报可选登录、靠事件 id 去重，不要求幂等键。"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.dat.schemas import (
    AnalyticsOut,
    BackupsOut,
    CampaignIn,
    CampaignOut,
    CampaignUpdate,
    ChannelIn,
    ChannelOut,
    ChannelReport,
    ChannelUpdate,
    DatPublicSettings,
    DatSettings,
    ExportKind,
    ExternalReport,
    Forecast,
    IgnoreIn,
    IssueStatus,
    Live,
    MetricDef,
    OpsReport,
    Overview,
    PaybackReport,
    PersonalStats,
    PurchaseAdvice,
    PurchaseAdviceSettings,
    QualityDaily,
    QualityIssueOut,
    QualityKind,
    ReportBrief,
    ReportOut,
    SchoolPeriodIn,
    SchoolPeriodOut,
    SchoolPeriodUpdate,
    TrackIn,
    TrackOut,
    WeatherImportIn,
    WeatherImportResult,
    WeatherIn,
    WeatherOut,
)
from app.dat.service import (
    backups,
    channels,
    definitions,
    exports,
    external,
    forecast,
    ops_report,
    overview,
    payback,
    personal,
    quality,
    tracking,
)
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/dat", tags=["dat"])

Reporter = Annotated[Principal, require_permission("dat.report.view")]
Exporter = Annotated[Principal, require_permission("dat.export")]
Configurer = Annotated[Principal, require_permission("plt.config.manage")]
ChannelAdmin = Annotated[Principal, require_permission("dat.channel.manage")]
ExternalAdmin = Annotated[Principal, require_permission("dat.external.manage")]
IdemKey = Annotated[str, Depends(idempotency.require_key)]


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


@router.get("/ops-report")
async def ops_report_route(session: DbSession, _: Reporter, start: date, end: date) -> OpsReport:
    """运营报表（DAT-08，S13a）：工单、异常、预约、拼团、未满足需求、租借。"""
    return await ops_report.ops_report(session, start, end)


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


@router.get("/public-settings")
async def get_public_settings(session: DbSession) -> DatPublicSettings:
    """不需要登录：小程序启动时读取一次（渠道码本机保留天数）。"""
    st = await tracking.get_settings(session)
    return DatPublicSettings(channel_keep_days=st.channel_keep_days)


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


# ---------- 获客渠道与营销活动（S13a，DAT-03） ----------


async def _idem(  # type: ignore[no-untyped-def]
    session: DbSession,
    name: str,
    p: Principal,
    key: str,
    body: dict,
    fn,
    status: int = 200,  # type: ignore[type-arg]
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=f"dat.{name}:{p.actor_id}", key=key, body=body, fn=do
    )


@router.get("/campaigns")
async def list_campaigns(session: DbSession, _: Reporter) -> list[CampaignOut]:
    return await channels.list_campaigns(session)


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
async def create_campaign(
    body: CampaignIn, session: DbSession, principal: ChannelAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "campaign.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: channels.create_campaign(session, body, actor=principal),
        201,
    )


@router.put("/campaigns/{campaign_id}", response_model=CampaignOut)
async def update_campaign(
    campaign_id: uuid.UUID,
    body: CampaignUpdate,
    session: DbSession,
    principal: ChannelAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "campaign.update",
        principal,
        key,
        {"id": str(campaign_id), **body.model_dump(mode="json")},
        lambda: channels.update_campaign(session, campaign_id, body, actor=principal),
    )


@router.get("/channels")
async def list_channels(session: DbSession, _: Reporter) -> list[ChannelOut]:
    return await channels.list_channels(session)


@router.post("/channels", response_model=ChannelOut, status_code=201)
async def create_channel(
    body: ChannelIn, session: DbSession, principal: ChannelAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "channel.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: channels.create_channel(session, body, actor=principal),
        201,
    )


@router.put("/channels/{channel_id}", response_model=ChannelOut)
async def update_channel(
    channel_id: uuid.UUID,
    body: ChannelUpdate,
    session: DbSession,
    principal: ChannelAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "channel.update",
        principal,
        key,
        {"id": str(channel_id), **body.model_dump(mode="json")},
        lambda: channels.update_channel(session, channel_id, body, actor=principal),
    )


@router.get("/channel-report")
async def channel_report(
    session: DbSession,
    _: Reporter,
    start: date,
    end: date,
    campaign_id: uuid.UUID | None = None,
) -> ChannelReport:
    """渠道报表：按渠道的打开次数、新用户、其中到过店；另给没有来源的新用户数。"""
    return await channels.report(session, start, end, campaign_id)


# ---------- 外部数据（S13d，DAT-09） ----------


@router.get("/external-report")
async def external_report(
    session: DbSession, _: Reporter, start: date, end: date
) -> ExternalReport:
    """外部因素报表：每天的日子类型、校历、天气与人次、收入，按因素分组的日均。"""
    return await external.report(session, start, end)


@router.get("/forecast")
async def get_forecast(
    session: DbSession, _: Reporter, days: Annotated[int, Query(ge=1, le=92)] = 14
) -> Forecast:
    """经营预测（S15，DAT-10）：未来 N 天每天的人次、经营收入预测与回测误差；仅供参考。"""
    return await forecast.forecast(session, days)


@router.get("/payback")
async def get_payback(session: DbSession, _: Reporter) -> PaybackReport:
    """桌游回本（S17，DAT-12）：开业累计，桌费按在桌时长分摊、租金直接归属。"""
    return await payback.payback(session)


@router.get("/purchase-advice")
async def get_purchase_advice(session: DbSession, _: Reporter) -> PurchaseAdvice:
    """采购建议（S17）：热门补货、新购、闲置处理。"""
    return await payback.advice(session)


@router.get("/purchase-advice/settings")
async def get_purchase_advice_settings(session: DbSession, _: Reporter) -> PurchaseAdviceSettings:
    return await payback.get_settings(session)


@router.put("/purchase-advice/settings")
async def put_purchase_advice_settings(
    session: DbSession, actor: Configurer, body: PurchaseAdviceSettings
) -> PurchaseAdviceSettings:
    """修改采购建议阈值（整份覆盖，自然幂等）。"""
    return await payback.put_settings(session, body, actor=actor)


@router.get("/weather")
async def list_weather(session: DbSession, _: Reporter, start: date, end: date) -> list[WeatherOut]:
    return await external.list_weather(session, start, end)


@router.put("/weather/{day}")
async def put_weather(
    day: date, body: WeatherIn, session: DbSession, principal: ExternalAdmin
) -> WeatherOut:
    """录入或修改一天的天气（按天覆盖，自然幂等）。"""
    return await external.put_weather(session, day, body, actor=principal)


@router.delete("/weather/{day}", status_code=204)
async def delete_weather(day: date, session: DbSession, principal: ExternalAdmin) -> Response:
    await external.delete_weather(session, day, actor=principal)
    return Response(status_code=204)


@router.post("/weather/import", response_model=WeatherImportResult)
async def import_weather(
    body: WeatherImportIn, session: DbSession, principal: ExternalAdmin, key: IdemKey
) -> JSONResponse:
    """CSV 导入（日期, 天气, 最高, 最低, 降水）；有错行时整批不导入。"""
    return await _idem(
        session,
        "weather.import",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: external.import_weather(session, body.csv, actor=principal),
    )


@router.get("/school-periods")
async def list_school_periods(session: DbSession, _: Reporter) -> list[SchoolPeriodOut]:
    return await external.list_periods(session)


@router.post("/school-periods", response_model=SchoolPeriodOut, status_code=201)
async def create_school_period(
    body: SchoolPeriodIn, session: DbSession, principal: ExternalAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "school.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: external.create_period(session, body, actor=principal),
        201,
    )


@router.put("/school-periods/{period_id}", response_model=SchoolPeriodOut)
async def update_school_period(
    period_id: uuid.UUID,
    body: SchoolPeriodUpdate,
    session: DbSession,
    principal: ExternalAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "school.update",
        principal,
        key,
        {"id": str(period_id), **body.model_dump(mode="json")},
        lambda: external.update_period(session, period_id, body, actor=principal),
    )


@router.delete("/school-periods/{period_id}", status_code=204)
async def delete_school_period(
    period_id: uuid.UUID, session: DbSession, principal: ExternalAdmin
) -> Response:
    await external.delete_period(session, period_id, actor=principal)
    return Response(status_code=204)
