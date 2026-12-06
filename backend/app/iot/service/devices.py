"""设备、区域、天线端口档案（IOT-01，I0 spec §3）与设置。"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound, Unauthorized
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iot.models import AntennaPort, Device, ReadZone
from app.iot.schemas import (
    DeviceIn,
    DeviceKeyOut,
    DeviceOut,
    DeviceUpdate,
    IotSettings,
    PortOut,
    PortsIn,
    ZoneIn,
    ZoneOut,
    ZoneUpdate,
)
from app.plt.service import audit, config
from app.str import service as str_service

SETTINGS_KEY = "iot.settings"


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> IotSettings:
    value = await config.get(session, SETTINGS_KEY)
    return IotSettings.model_validate(value) if value else IotSettings()


async def put_settings(
    session: AsyncSession, data: IotSettings, *, actor: Principal
) -> IotSettings:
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
        action="iot.settings",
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
        IotSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 设备 ----------


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _new_key() -> tuple[str, str]:
    key = "dk_" + secrets.token_urlsafe(24)
    return key, hash_key(key)


def is_online(d: Device, s: IotSettings, now: datetime) -> bool:
    return (
        d.active
        and d.last_seen_at is not None
        and now - d.last_seen_at < timedelta(seconds=s.offline_seconds)
    )


async def _zone_codes(session: AsyncSession) -> dict[uuid.UUID, str]:
    rows = await session.execute(
        select(ReadZone.id, ReadZone.code).where(ReadZone.store_id == current_store_id())
    )
    return dict(rows.tuples().all())


async def _device_outs(session: AsyncSession, devices: list[Device]) -> list[DeviceOut]:
    s = await get_settings(session)
    now = clock.now()
    zones = await _zone_codes(session)
    ports: dict[uuid.UUID, list[PortOut]] = {}
    if devices:
        for p in await session.scalars(
            select(AntennaPort)
            .where(AntennaPort.device_id.in_([d.id for d in devices]))
            .order_by(AntennaPort.port)
        ):
            ports.setdefault(p.device_id, []).append(
                PortOut(port=p.port, zone_id=p.zone_id, zone_code=zones.get(p.zone_id, "?"))
            )
    return [
        DeviceOut(
            id=d.id,
            code=d.code,
            name=d.name,
            active=d.active,
            online=is_online(d, s, now),
            last_heartbeat_at=d.last_heartbeat_at,
            last_seen_at=d.last_seen_at,
            ports=ports.get(d.id, []),
            created_at=d.created_at,
            version=d.version,
        )
        for d in devices
    ]


async def list_devices(session: AsyncSession) -> list[DeviceOut]:
    rows = list(
        await session.scalars(
            select(Device).where(Device.store_id == current_store_id()).order_by(Device.code)
        )
    )
    return await _device_outs(session, rows)


async def _device(session: AsyncSession, device_id: uuid.UUID, *, lock: bool = False) -> Device:
    stmt = select(Device).where(Device.id == device_id, Device.store_id == current_store_id())
    if lock:
        stmt = stmt.with_for_update()
    d = await session.scalar(stmt)
    if d is None:
        raise NotFound("IOT_DEVICE_NOT_FOUND", "设备不存在")
    return d


async def create_device(session: AsyncSession, data: DeviceIn, *, actor: Principal) -> DeviceKeyOut:
    key, key_hash = _new_key()
    d = Device(
        id=new_id(),
        store_id=current_store_id(),
        code=data.code,
        name=data.name,
        active=True,
        key_hash=key_hash,
        offline=False,
        created_at=clock.now(),
        version=1,
    )
    try:
        async with session.begin_nested():
            session.add(d)
            await session.flush()
    except IntegrityError as e:
        raise Conflict("IOT_DEVICE_CODE", "设备编号已存在") from e
    await audit.record(
        session,
        actor=actor,
        action="iot.device.create",
        target_type="iot_device",
        target_id=d.id,
        after=data.model_dump(mode="json"),
    )
    (out,) = await _device_outs(session, [d])
    return DeviceKeyOut(device=out, key=key)


async def update_device(
    session: AsyncSession, device_id: uuid.UUID, data: DeviceUpdate, *, actor: Principal
) -> DeviceOut:
    d = await _device(session, device_id, lock=True)
    if d.version != data.version:
        raise Conflict("IOT_VERSION_CONFLICT", "已在别处修改，请刷新后重试")
    before = {"name": d.name, "active": d.active}
    d.name, d.active = data.name, data.active
    if not d.active:
        d.offline = False  # 停用不再检查离线
    d.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.device.update",
        target_type="iot_device",
        target_id=d.id,
        before=before,
        after={"name": d.name, "active": d.active},
    )
    (out,) = await _device_outs(session, [d])
    return out


async def rotate_key(
    session: AsyncSession, device_id: uuid.UUID, *, actor: Principal
) -> DeviceKeyOut:
    d = await _device(session, device_id, lock=True)
    key, d.key_hash = _new_key()
    d.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.device.rotate_key",
        target_type="iot_device",
        target_id=d.id,
    )
    (out,) = await _device_outs(session, [d])
    return DeviceKeyOut(device=out, key=key)


async def set_ports(
    session: AsyncSession, device_id: uuid.UUID, data: PortsIn, *, actor: Principal
) -> DeviceOut:
    d = await _device(session, device_id, lock=True)
    if d.version != data.version:
        raise Conflict("IOT_VERSION_CONFLICT", "已在别处修改，请刷新后重试")
    nums = [p.port for p in data.ports]
    if len(set(nums)) != len(nums):
        raise AppError("IOT_PORT_ZONE", "端口号重复", status_code=422)
    zones = await _zone_codes(session)
    if any(p.zone_id not in zones for p in data.ports):
        raise AppError("IOT_PORT_ZONE", "区域不存在", status_code=422)
    before = [
        {"port": p.port, "zone_id": str(p.zone_id)}
        for p in await session.scalars(select(AntennaPort).where(AntennaPort.device_id == d.id))
    ]
    await session.execute(delete(AntennaPort).where(AntennaPort.device_id == d.id))
    for p in data.ports:
        session.add(AntennaPort(device_id=d.id, port=p.port, zone_id=p.zone_id))
    d.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.device.ports",
        target_type="iot_device",
        target_id=d.id,
        before=before,
        after=[p.model_dump(mode="json") for p in data.ports],
    )
    (out,) = await _device_outs(session, [d])
    return out


async def authenticate(session: AsyncSession, key: str | None) -> Device:
    """上报鉴权：X-Device-Key → 设备。错误密钥 401，停用 403。"""
    d = await session.scalar(select(Device).where(Device.key_hash == hash_key(key or "")))
    if d is None or not key:
        raise Unauthorized("IOT_DEVICE_KEY", "设备密钥不对")
    if not d.active:
        raise Forbidden("IOT_DEVICE_DISABLED", "设备已停用")
    return d


# ---------- 区域 ----------


async def _zone_outs(session: AsyncSession, zones: list[ReadZone]) -> list[ZoneOut]:
    tables = {t.id: t.code for t in await str_service.list_tables(session)}
    return [
        ZoneOut(
            id=z.id,
            code=z.code,
            name=z.name,
            kind=z.kind,  # type: ignore[arg-type]
            table_id=z.table_id,
            table_code=tables.get(z.table_id) if z.table_id else None,
            shelf_zone_id=z.shelf_zone_id,
            version=z.version,
        )
        for z in zones
    ]


async def list_zones(session: AsyncSession) -> list[ZoneOut]:
    rows = list(
        await session.scalars(
            select(ReadZone).where(ReadZone.store_id == current_store_id()).order_by(ReadZone.code)
        )
    )
    return await _zone_outs(session, rows)


async def _check_zone_refs(
    session: AsyncSession, kind: str, table_id: uuid.UUID | None, shelf_id: uuid.UUID | None
) -> None:
    if kind == "TABLE":
        if table_id is None or table_id not in {
            t.id for t in await str_service.list_tables(session)
        }:
            raise AppError("IOT_ZONE_TABLE", "桌位区域要选一张存在的桌", status_code=422)
    elif table_id is not None:
        raise AppError("IOT_ZONE_TABLE", "只有桌位区域能关联桌", status_code=422)
    if kind != "SHELF" and shelf_id is not None:
        raise AppError("IOT_ZONE_TABLE", "只有货架区域能关联货架层", status_code=422)


async def create_zone(session: AsyncSession, data: ZoneIn, *, actor: Principal) -> ZoneOut:
    await _check_zone_refs(session, data.kind, data.table_id, data.shelf_zone_id)
    z = ReadZone(
        id=new_id(),
        store_id=current_store_id(),
        created_at=clock.now(),
        version=1,
        **data.model_dump(),
    )
    try:
        async with session.begin_nested():
            session.add(z)
            await session.flush()
    except IntegrityError as e:
        raise Conflict("IOT_ZONE_CODE", "区域编号已存在") from e
    await audit.record(
        session,
        actor=actor,
        action="iot.zone.create",
        target_type="iot_zone",
        target_id=z.id,
        after=data.model_dump(mode="json"),
    )
    (out,) = await _zone_outs(session, [z])
    return out


async def update_zone(
    session: AsyncSession, zone_id: uuid.UUID, data: ZoneUpdate, *, actor: Principal
) -> ZoneOut:
    z = await session.scalar(
        select(ReadZone)
        .where(ReadZone.id == zone_id, ReadZone.store_id == current_store_id())
        .with_for_update()
    )
    if z is None:
        raise NotFound("IOT_ZONE_NOT_FOUND", "区域不存在")
    if z.version != data.version:
        raise Conflict("IOT_VERSION_CONFLICT", "已在别处修改，请刷新后重试")
    await _check_zone_refs(session, z.kind, data.table_id, data.shelf_zone_id)
    before = {"name": z.name, "table_id": str(z.table_id) if z.table_id else None}
    z.name, z.table_id, z.shelf_zone_id = data.name, data.table_id, data.shelf_zone_id
    z.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.zone.update",
        target_type="iot_zone",
        target_id=z.id,
        before=before,
        after=data.model_dump(mode="json", exclude={"version"}),
    )
    (out,) = await _zone_outs(session, [z])
    return out
