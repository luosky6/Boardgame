"""影子模式（IOT-05，I0 spec §6）：只给登记建议，人工核验后才经 GAM 登记在桌。

系统永远不会因为 RFID 自动登记、改桌、解绑或归位。
"""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.iot.models import (
    SUG_ACCEPTED,
    SUG_DISMISSED,
    SUG_EXPIRED,
    SUG_OPEN,
    ReadZone,
    Suggestion,
    TagState,
)
from app.iot.schemas import DismissIn, Evidence, IotSettings, ShadowStats, SuggestionOut
from app.plt.service import audit
from app.ses import service as ses
from app.str import service as str_service

PLACEABLE = ("ON_SHELF", "TO_RESHELVE", "ON_TABLE")  # 与 GAM 在桌登记一致；登记时 GAM 会再校验
LIST_MAX = 200


async def _open_of(session: AsyncSession, copy_id: uuid.UUID) -> Suggestion | None:
    return await session.scalar(
        select(Suggestion)
        .where(Suggestion.copy_id == copy_id, Suggestion.status == SUG_OPEN)
        .with_for_update()
    )


def _close(sug: Suggestion, status: str, reason: str, by: str | None, now: datetime) -> None:
    sug.status, sug.close_reason, sug.closed_by, sug.closed_at = status, reason, by, now


async def on_tag(
    session: AsyncSession,
    t: TagState,
    zones: dict[uuid.UUID, ReadZone],
    s: IotSettings,
    now: datetime,
) -> bool:
    """标签状态变化后：该建议的生成建议，离开的让旧建议过期。返回是否新生成。"""
    current = await _open_of(session, t.copy_id)
    zone = (
        zones.get(t.confirmed_zone_id) if t.state == "CONFIRMED" and t.confirmed_zone_id else None
    )
    if zone is None or zone.kind != "TABLE" or zone.table_id is None:
        if current is not None and t.state in ("MISSING", "CONFIRMED"):
            _close(current, SUG_EXPIRED, "标签离开了这张桌", None, now)
        return False
    if current is not None:
        if current.table_id == zone.table_id:
            return False
        _close(current, SUG_EXPIRED, "标签到了别的区域", None, now)
        await session.flush()
    if s.binding_mode != "SHADOW":
        return False
    ts_id = (await ses.open_sessions(session, [zone.table_id])).get(zone.table_id)
    if ts_id is None:
        return False  # 桌没开台
    copy = await gam.get_copy(session, t.copy_id)
    if copy.status not in PLACEABLE or copy.table_id == zone.table_id:
        return False
    made = await session.scalar(
        insert(Suggestion)
        .values(
            id=new_id(),
            store_id=current_store_id(),
            copy_id=t.copy_id,
            epc=t.epc,
            zone_id=zone.id,
            table_id=zone.table_id,
            table_session_id=ts_id,
            status=SUG_OPEN,
            evidence=t.evidence,
            created_at=now,
            misread=False,
        )
        .on_conflict_do_nothing(
            index_elements=["copy_id"], index_where=Suggestion.status == SUG_OPEN
        )
        .returning(Suggestion.id)
    )
    return made is not None


async def expire_stale(session: AsyncSession, s: IotSettings, now: datetime) -> int:
    """定时任务：超时、桌位会话已关闭、已经登记在这张桌（别人手工登记了）的建议过期。"""
    rows = list(
        await session.scalars(
            select(Suggestion)
            .where(Suggestion.store_id == current_store_id(), Suggestion.status == SUG_OPEN)
            .with_for_update(skip_locked=True)
        )
    )
    if not rows:
        return 0
    sessions = await ses.open_sessions(session, list({r.table_id for r in rows}))
    n = 0
    for r in rows:
        reason = None
        if now - r.created_at >= timedelta(minutes=s.suggestion_ttl_minutes):
            reason = "超时未处理"
        elif sessions.get(r.table_id) != r.table_session_id:
            reason = "桌位会话已结束"
        elif (await gam.get_copy(session, r.copy_id)).table_id == r.table_id:
            reason = "已经登记在这张桌"
        if reason:
            _close(r, SUG_EXPIRED, reason, None, now)
            n += 1
    await session.flush()
    return n


async def _locked(session: AsyncSession, sid: uuid.UUID) -> Suggestion:
    r = await session.scalar(
        select(Suggestion)
        .where(Suggestion.id == sid, Suggestion.store_id == current_store_id())
        .with_for_update()
    )
    if r is None:
        raise NotFound("IOT_SUGGESTION_NOT_FOUND", "建议不存在")
    if r.status != SUG_OPEN:
        raise Conflict("IOT_SUGGESTION_CLOSED", "这条建议已经处理或过期")
    return r


async def accept(session: AsyncSession, sid: uuid.UUID, *, actor: Principal) -> SuggestionOut:
    """人工核验后登记在桌：走 GAM 的在桌登记（权限、状态、开台都由 GAM 校验）。"""
    r = await _locked(session, sid)
    await gam.place(session, r.copy_id, gam.PlaceIn(table_id=r.table_id), actor=actor)
    _close(r, SUG_ACCEPTED, "人工核验后登记", actor.actor_id, clock.now())
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.suggestion.accept",
        target_type="iot_suggestion",
        target_id=r.id,
        after={"copy_id": str(r.copy_id), "table_id": str(r.table_id)},
    )
    (out,) = await _outs(session, [r])
    return out


async def dismiss(
    session: AsyncSession, sid: uuid.UUID, data: DismissIn, *, actor: Principal
) -> SuggestionOut:
    r = await _locked(session, sid)
    _close(r, SUG_DISMISSED, data.reason, actor.actor_id, clock.now())
    r.misread = data.misread
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iot.suggestion.dismiss",
        target_type="iot_suggestion",
        target_id=r.id,
        after={"misread": data.misread},
        reason=data.reason,
    )
    (out,) = await _outs(session, [r])
    return out


async def _outs(session: AsyncSession, rows: list[Suggestion]) -> list[SuggestionOut]:
    labels = await gam.copy_labels(session, list({r.copy_id for r in rows}))
    tables = {t.id: t.code for t in await str_service.list_tables(session)}
    zones = {
        z.id: z.code
        for z in await session.scalars(
            select(ReadZone).where(ReadZone.store_id == current_store_id())
        )
    }
    out = []
    for r in rows:
        code, _, name = labels.get(r.copy_id, "? · ?").partition(" · ")
        out.append(
            SuggestionOut(
                id=r.id,
                copy_id=r.copy_id,
                copy_code=code,
                title_name=name,
                table_id=r.table_id,
                table_code=tables.get(r.table_id, "?"),
                zone_code=zones.get(r.zone_id, "?"),
                status=r.status,  # type: ignore[arg-type]
                evidence=[Evidence.model_validate(e) for e in r.evidence],
                created_at=r.created_at,
                closed_at=r.closed_at,
                close_reason=r.close_reason,
                misread=r.misread,
            )
        )
    return out


async def list_suggestions(
    session: AsyncSession, status: str | None = SUG_OPEN
) -> list[SuggestionOut]:
    stmt = select(Suggestion).where(Suggestion.store_id == current_store_id())
    if status:
        stmt = stmt.where(Suggestion.status == status)
    rows = list(await session.scalars(stmt.order_by(Suggestion.created_at.desc()).limit(LIST_MAX)))
    return await _outs(session, rows)


async def stats(session: AsyncSession, first: date, last: date) -> ShadowStats:
    t0, t1 = await str_service.day_bounds(session, first, last)
    rows = await session.execute(
        select(Suggestion.status, Suggestion.misread, func.count())
        .where(
            Suggestion.store_id == current_store_id(),
            Suggestion.created_at >= t0,
            Suggestion.created_at < t1,
        )
        .group_by(Suggestion.status, Suggestion.misread)
    )
    n: dict[str, int] = {}
    misread = 0
    for status, mis, c in rows.tuples().all():
        n[status] = n.get(status, 0) + c
        if status == SUG_DISMISSED and mis:
            misread += c
    acc, dis = n.get(SUG_ACCEPTED, 0), n.get(SUG_DISMISSED, 0)
    return ShadowStats(
        suggested=sum(n.values()),
        accepted=acc,
        dismissed=dis,
        misread=misread,
        expired=n.get(SUG_EXPIRED, 0),
        open=n.get(SUG_OPEN, 0),
        accept_rate=round(acc / (acc + dis), 4) if acc + dis else None,
    )
