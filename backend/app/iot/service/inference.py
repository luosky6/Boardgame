"""区域推断（IOT-04，I0 spec §5）：规则 + 状态机，不用机器学习。

状态只是观测：任何变化都不改在桌记录、库存状态和计费（rfid.md §3）。
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.gam import service as gam
from app.iot.models import Observation, ReadZone, TagState
from app.iot.schemas import IotSettings, TagStateOut


@dataclass(frozen=True)
class ZoneReads:
    zone_id: uuid.UUID
    reads: int
    avg_rssi: float


def decide(
    t: TagState, reads: list[ZoneReads], last_read: datetime | None, now: datetime, s: IotSettings
) -> bool:
    """按窗口内各区域的读到次数和平均 RSSI 更新状态（原地修改），返回状态是否变化。"""
    before = (t.state, t.candidate_zone_id, t.confirmed_zone_id)
    if last_read is not None and (t.last_seen_at is None or last_read > t.last_seen_at):
        t.last_seen_at = last_read
    qualified = sorted(
        (r for r in reads if r.reads >= s.min_reads), key=lambda r: r.avg_rssi, reverse=True
    )

    def move(state: str) -> None:
        if t.state != state:
            t.state, t.state_since = state, now

    if not qualified:
        if t.last_seen_at is not None and now - t.last_seen_at >= timedelta(
            seconds=s.missing_seconds
        ):
            move("MISSING")
            t.candidate_zone_id = t.candidate_since = None
            t.confirmed_zone_id = None
    elif len(qualified) > 1 and qualified[0].avg_rssi - qualified[1].avg_rssi < s.rssi_margin:
        move("UNCERTAIN")  # 串读：保留上次确认的区域，不给新候选
        t.candidate_zone_id = t.candidate_since = None
    else:
        zone = qualified[0].zone_id
        if t.state == "CONFIRMED" and t.confirmed_zone_id == zone:
            pass  # 仍在原区域
        elif t.candidate_zone_id != zone:
            t.candidate_zone_id, t.candidate_since = zone, now
            move("CANDIDATE")
            if s.confirm_seconds == 0:
                t.confirmed_zone_id, t.confirmed_at = zone, now
                move("CONFIRMED")
        elif t.candidate_since is not None and now - t.candidate_since >= timedelta(
            seconds=s.confirm_seconds
        ):
            t.confirmed_zone_id, t.confirmed_at = zone, now
            move("CONFIRMED")
    return (t.state, t.candidate_zone_id, t.confirmed_zone_id) != before


async def zone_codes(session: AsyncSession) -> dict[uuid.UUID, ReadZone]:
    return {
        z.id: z
        for z in await session.scalars(
            select(ReadZone).where(ReadZone.store_id == current_store_id())
        )
    }


async def evaluate(
    session: AsyncSession, epcs: list[str], now: datetime, s: IotSettings
) -> list[tuple[TagState, bool]]:
    """重新计算这些 EPC（只算已登记为 UHF 凭证的），返回 (状态, 是否变化)。"""
    store = current_store_id()
    copies = await gam.copies_by_epc(session, sorted(set(epcs)))
    if not copies:
        return []
    known = sorted(copies)
    await session.execute(
        insert(TagState)
        .values(
            [
                {
                    "store_id": store,
                    "epc": e,
                    "copy_id": copies[e],
                    "state": "UNKNOWN",
                    "state_since": now,
                    "updated_at": now,
                    "evidence": [],
                }
                for e in known
            ]
        )
        .on_conflict_do_nothing()
    )
    tags = {
        t.epc: t
        for t in await session.scalars(
            select(TagState)
            .where(TagState.store_id == store, TagState.epc.in_(known))
            .order_by(TagState.epc)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    since = now - timedelta(seconds=s.window_seconds)
    rows = await session.execute(
        select(
            Observation.epc,
            Observation.zone_id,
            func.count(),
            func.avg(Observation.rssi),
            func.max(Observation.read_at),
        )
        .where(
            Observation.store_id == store,
            Observation.epc.in_(known),
            Observation.read_at > since,
            Observation.read_at <= now,
        )
        .group_by(Observation.epc, Observation.zone_id)
    )
    reads: dict[str, list[ZoneReads]] = {}
    last: dict[str, datetime] = {}
    for epc, zone_id, n, avg, latest in rows.tuples().all():
        reads.setdefault(epc, []).append(ZoneReads(zone_id, n, round(float(avg), 1)))
        last[epc] = max(last.get(epc, latest), latest)
    zones = await zone_codes(session)
    out = []
    for e in known:
        t = tags[e]
        t.copy_id = copies[e]  # 换过标签时跟着走
        changed = decide(t, reads.get(e, []), last.get(e), now, s)
        t.evidence = [
            {
                "zone_id": str(r.zone_id),
                "zone_code": zones[r.zone_id].code if r.zone_id in zones else "?",
                "reads": r.reads,
                "avg_rssi": r.avg_rssi,
            }
            for r in sorted(reads.get(e, []), key=lambda r: -r.avg_rssi)
        ]
        t.updated_at = now
        out.append((t, changed))
    await session.flush()
    return out


async def list_tags(session: AsyncSession) -> list[TagStateOut]:
    """标签推断状态（最近读到的在前）。"""
    from app.iot.schemas import Evidence

    tags = list(
        await session.scalars(
            select(TagState)
            .where(TagState.store_id == current_store_id())
            .order_by(TagState.last_seen_at.desc().nulls_last())
            .limit(500)
        )
    )
    labels = await gam.copy_labels(session, list({t.copy_id for t in tags}))
    zones = await zone_codes(session)
    out = []
    for t in tags:
        code, _, name = labels.get(t.copy_id, "? · ?").partition(" · ")
        zid = t.confirmed_zone_id if t.state == "CONFIRMED" else t.candidate_zone_id
        out.append(
            TagStateOut(
                epc=t.epc,
                copy_id=t.copy_id,
                copy_code=code,
                title_name=name,
                state=t.state,  # type: ignore[arg-type]
                state_since=t.state_since,
                zone_code=zones[zid].code if zid in zones else None,
                last_seen_at=t.last_seen_at,
                evidence=[Evidence.model_validate(e) for e in t.evidence],
            )
        )
    return out
