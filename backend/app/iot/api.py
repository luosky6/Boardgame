"""IOT 接口（I0 spec §9）。上报接口用设备密钥鉴权，其余用员工会话。"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse

from app.core.auth import Principal, require_permission
from app.core.db import DbSession
from app.iot.schemas import (
    DeviceIn,
    DeviceKeyOut,
    DeviceOut,
    DeviceUpdate,
    DismissIn,
    IngestIn,
    IngestOut,
    IotSettings,
    PortsIn,
    ShadowStats,
    SuggestionOut,
    TagStateOut,
    ZoneIn,
    ZoneOut,
    ZoneUpdate,
)
from app.iot.service import binding, devices, health, inference, ingest
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/iot", tags=["iot"])

Viewer = Annotated[Principal, require_permission("iot.view")]
Manager = Annotated[Principal, require_permission("iot.manage")]
Placer = Annotated[Principal, require_permission("gam.placement.manage")]
Configurer = Annotated[Principal, require_permission("plt.config.manage")]
IdemKey = Annotated[str, Depends(idempotency.require_key)]
DeviceKey = Annotated[str | None, Header(alias="X-Device-Key")]


async def _idem(  # type: ignore[no-untyped-def]
    session: DbSession, name: str, p: Principal, key: str, body: dict, fn, status: int = 200
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=f"iot.{name}:{p.actor_id}", key=key, body=body, fn=do
    )


# ---------- 上报（设备密钥） ----------


@router.post("/ingest")
async def ingest_batch(
    body: IngestIn, session: DbSession, x_device_key: DeviceKey = None
) -> IngestOut:
    """网关批量上报观测：同一设备同一批号只处理一次（重放返回第一次的结果）。"""
    device = await devices.authenticate(session, x_device_key)
    return await ingest.ingest(session, device, body)


@router.post("/heartbeat", status_code=204)
async def heartbeat(session: DbSession, x_device_key: DeviceKey = None) -> Response:
    from app.core import clock

    device = await devices.authenticate(session, x_device_key)
    await health.seen(session, device, clock.now(), heartbeat=True)
    return Response(status_code=204)


# ---------- 档案 ----------


@router.get("/devices")
async def list_devices(session: DbSession, _: Viewer) -> list[DeviceOut]:
    return await devices.list_devices(session)


@router.post("/devices", response_model=DeviceKeyOut, status_code=201)
async def create_device(
    body: DeviceIn, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    """新建设备；上报密钥只在这次返回。"""
    return await _idem(
        session,
        "device.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: devices.create_device(session, body, actor=principal),
        201,
    )


@router.put("/devices/{device_id}", response_model=DeviceOut)
async def update_device(
    device_id: uuid.UUID, body: DeviceUpdate, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "device.update",
        principal,
        key,
        {"id": str(device_id), **body.model_dump(mode="json")},
        lambda: devices.update_device(session, device_id, body, actor=principal),
    )


@router.post("/devices/{device_id}/rotate-key", response_model=DeviceKeyOut)
async def rotate_key(
    device_id: uuid.UUID, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "device.rotate",
        principal,
        key,
        {"id": str(device_id)},
        lambda: devices.rotate_key(session, device_id, actor=principal),
    )


@router.put("/devices/{device_id}/ports", response_model=DeviceOut)
async def set_ports(
    device_id: uuid.UUID, body: PortsIn, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    """整体替换这台设备的端口 → 区域映射。"""
    return await _idem(
        session,
        "device.ports",
        principal,
        key,
        {"id": str(device_id), **body.model_dump(mode="json")},
        lambda: devices.set_ports(session, device_id, body, actor=principal),
    )


@router.get("/zones")
async def list_zones(session: DbSession, _: Viewer) -> list[ZoneOut]:
    return await devices.list_zones(session)


@router.post("/zones", response_model=ZoneOut, status_code=201)
async def create_zone(
    body: ZoneIn, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "zone.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: devices.create_zone(session, body, actor=principal),
        201,
    )


@router.put("/zones/{zone_id}", response_model=ZoneOut)
async def update_zone(
    zone_id: uuid.UUID, body: ZoneUpdate, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "zone.update",
        principal,
        key,
        {"id": str(zone_id), **body.model_dump(mode="json")},
        lambda: devices.update_zone(session, zone_id, body, actor=principal),
    )


# ---------- 推断与建议 ----------


@router.get("/tags")
async def list_tags(session: DbSession, _: Viewer) -> list[TagStateOut]:
    """标签推断状态（观测状态，不是业务状态）。"""
    return await inference.list_tags(session)


@router.get("/suggestions")
async def list_suggestions(
    session: DbSession,
    _: Viewer,
    status: Literal["OPEN", "ACCEPTED", "DISMISSED", "EXPIRED"] | None = "OPEN",
) -> list[SuggestionOut]:
    return await binding.list_suggestions(session, status)


@router.post("/suggestions/{suggestion_id}/accept", response_model=SuggestionOut)
async def accept_suggestion(
    suggestion_id: uuid.UUID, session: DbSession, principal: Placer, key: IdemKey
) -> JSONResponse:
    """人工核验后登记在桌（走 GAM 在桌登记）。"""
    return await _idem(
        session,
        "suggestion.accept",
        principal,
        key,
        {"id": str(suggestion_id)},
        lambda: binding.accept(session, suggestion_id, actor=principal),
    )


@router.post("/suggestions/{suggestion_id}/dismiss", response_model=SuggestionOut)
async def dismiss_suggestion(
    suggestion_id: uuid.UUID, body: DismissIn, session: DbSession, principal: Viewer, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "suggestion.dismiss",
        principal,
        key,
        {"id": str(suggestion_id), **body.model_dump(mode="json")},
        lambda: binding.dismiss(session, suggestion_id, body, actor=principal),
    )


@router.get("/shadow-stats")
async def shadow_stats(session: DbSession, _: Viewer, start: date, end: date) -> ShadowStats:
    return await binding.stats(session, start, end)


# ---------- 设置 ----------


@router.get("/settings")
async def get_settings(session: DbSession, _: Viewer) -> IotSettings:
    return await devices.get_settings(session)


@router.put("/settings")
async def put_settings(body: IotSettings, session: DbSession, principal: Configurer) -> IotSettings:
    return await devices.put_settings(session, body, actor=principal)
