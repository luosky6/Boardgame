"""上报与观测入库（IOT-02 / 03，I0 spec §4）：设备密钥鉴权、批号幂等、校验、入库，再触发推断。"""

import re
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.store import current_store_id
from app.iot.models import AntennaPort, Device, IngestBatch, Observation
from app.iot.schemas import IngestIn, IngestOut
from app.iot.service import binding, health, inference
from app.iot.service.devices import get_settings

EPC_RE = re.compile(r"^[0-9A-F]{8,64}$")  # 与 GAM 的 UHF 凭证规范化一致
FUTURE = timedelta(seconds=60)
PAST = timedelta(hours=24)


def normalize_epc(raw: str) -> str | None:
    epc = re.sub(r"[\s:-]", "", raw).upper()
    return epc if EPC_RE.match(epc) else None


async def ingest(session: AsyncSession, device: Device, data: IngestIn) -> IngestOut:
    now = clock.now()
    claimed = await session.scalar(
        insert(IngestBatch)
        .values(device_id=device.id, batch_id=data.batch_id, received_at=now, result={})
        .on_conflict_do_nothing()
        .returning(IngestBatch.batch_id)
    )
    if claimed is None:  # 重放：返回第一次的结果，不重复入库
        first = await session.get(IngestBatch, (device.id, data.batch_id))
        assert first is not None
        return IngestOut(**{**first.result, "replay": True})

    ports = {
        p.port: p.zone_id
        for p in await session.scalars(
            select(AntennaPort).where(AntennaPort.device_id == device.id)
        )
    }
    store = current_store_id()
    rows, dropped_port, dropped_clock, bad_epc = [], 0, 0, 0
    for o in data.observations:
        zone = ports.get(o.port)
        if zone is None:
            dropped_port += 1
            continue
        if o.read_at > now + FUTURE or o.read_at < now - PAST:
            dropped_clock += 1
            continue
        epc = normalize_epc(o.epc)
        if epc is None:
            bad_epc += 1
            continue
        rows.append(
            {
                "store_id": store,
                "device_id": device.id,
                "port": o.port,
                "zone_id": zone,
                "epc": epc,
                "rssi": o.rssi,
                "read_at": o.read_at,
                "received_at": now,
            }
        )
    if rows:
        await session.execute(insert(Observation).values(rows))
    epcs = sorted({r["epc"] for r in rows})
    s = await get_settings(session)
    tags = await inference.evaluate(session, epcs, now, s)
    known = {t.epc for t, _ in tags}
    zones = await inference.zone_codes(session)
    for t, changed in tags:
        if changed:
            await binding.on_tag(session, t, zones, s, now)
    await health.seen(session, device, now, heartbeat=False)
    out = IngestOut(
        accepted=len(rows),
        dropped_port=dropped_port,
        dropped_clock=dropped_clock,
        unknown_tags=len([e for e in epcs if e not in known]) + bad_epc,
        replay=False,
    )
    batch = await session.get(IngestBatch, (device.id, data.batch_id))
    assert batch is not None
    batch.result = out.model_dump(exclude={"replay"})
    await session.flush()
    return out


async def tick(session: AsyncSession) -> int:
    """定时任务：没有新观测的标签也要按时转 MISSING；过期建议。返回状态变化数。"""
    from app.iot.models import TagState

    now = clock.now()
    s = await get_settings(session)
    epcs = list(
        await session.scalars(
            select(TagState.epc).where(
                TagState.store_id == current_store_id(), TagState.state != "MISSING"
            )
        )
    )
    changed = 0
    if epcs:
        zones = await inference.zone_codes(session)
        for t, c in await inference.evaluate(session, epcs, now, s):
            if c:
                changed += 1
                await binding.on_tag(session, t, zones, s, now)
    await binding.expire_stale(session, s, now)
    return changed


async def purge(session: AsyncSession) -> int:
    """定时任务：删除超过保留期的原始观测和批次记录。"""
    s = await get_settings(session)
    cutoff = clock.now() - timedelta(days=s.retention_days)
    res = await session.execute(delete(Observation).where(Observation.received_at < cutoff))
    await session.execute(delete(IngestBatch).where(IngestBatch.received_at < cutoff))
    return res.rowcount or 0  # type: ignore[attr-defined]
