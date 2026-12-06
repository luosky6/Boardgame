"""设备健康（IOT-07，I0 spec §7）：超时没有心跳也没有观测 → DEVICE_OFFLINE；恢复 → DEVICE_ONLINE。

OPS 订阅这两个事件打开、关闭异常"设备离线"。离线不改任何业务状态。
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.iot.models import Device
from app.plt.service import events

SYSTEM = Principal(actor_type="SYSTEM", actor_id="iot.health")


async def _publish(session: AsyncSession, d: Device, event_type: str) -> None:
    await events.publish(
        session,
        event_type,
        {"device_id": str(d.id), "code": d.code},
        entity_refs={"device_id": str(d.id)},
        entity_key=f"device:{d.id}",
        actor=SYSTEM,
    )


async def seen(session: AsyncSession, d: Device, now: datetime, *, heartbeat: bool) -> None:
    """收到心跳或观测：更新时刻；之前离线的发 DEVICE_ONLINE。"""
    locked = await session.scalar(select(Device).where(Device.id == d.id).with_for_update())
    assert locked is not None
    if heartbeat:
        locked.last_heartbeat_at = now
    locked.last_seen_at = now
    if locked.offline:
        locked.offline = False
        await _publish(session, locked, "DEVICE_ONLINE")
    await session.flush()


async def check(session: AsyncSession) -> int:
    """定时任务：启用、上报过、超时未上报的设备标记离线并发事件（每台只发一次）。"""
    from app.iot.service.devices import get_settings

    s = await get_settings(session)
    cutoff = clock.now() - timedelta(seconds=s.offline_seconds)
    rows = list(
        await session.scalars(
            select(Device)
            .where(
                Device.store_id == current_store_id(),
                Device.active,
                Device.offline.is_(False),
                Device.last_seen_at.is_not(None),
                Device.last_seen_at < cutoff,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for d in rows:
        d.offline = True
        await _publish(session, d, "DEVICE_OFFLINE")
    await session.flush()
    return len(rows)
