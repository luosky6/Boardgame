"""登记（OPS-06，S8b spec §5）：未满足需求、流失原因；顾客在桌游详情点"想玩"。

- 流失原因只由店员登记，不关联顾客。
- 顾客"想玩"：作品上架且没有在架库存才记；同人同作品同营业日一条。user_id 只用于去重，不对外显示。
- 店员登记后 10 分钟内可以删除自己的（录错），之后只追加不改。
"""

import uuid
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.iam import service as iam
from app.ops.models import SRC_STAFF, SRC_USER, ChurnRecord, UnmetDemand
from app.ops.schemas import (
    CountRow,
    RegistrationIn,
    RegistrationOut,
    RegistrationSummary,
    WantIn,
    WantOut,
)
from app.ops.service.settings import get_settings
from app.plt.service import dicts
from app.str import service as str_service

MAX_RANGE_DAYS = 92


async def _outs(
    session: AsyncSession,
    unmet: list[UnmetDemand],
    churn: list[ChurnRecord],
    viewer: Principal | None,
) -> list[RegistrationOut]:
    titles = await gam.title_names(session, list({u.title_id for u in unmet if u.title_id}))
    staff = await iam.staff_names(
        session,
        list({u.staff_id for u in unmet if u.staff_id} | {c.staff_id for c in churn}),
    )
    now = clock.now()
    me = viewer.staff_id if viewer else None
    minutes = (await get_settings(session)).registration_delete_minutes
    window = timedelta(minutes=minutes)

    def deletable(staff_id: uuid.UUID | None, at: object) -> bool:
        return (
            minutes > 0 and me is not None and staff_id == me and now - at <= window  # type: ignore[operator]
        )

    out = [
        RegistrationOut(
            id=u.id,
            kind="UNMET",
            sub_kind=u.kind,
            source=u.source,  # type: ignore[arg-type]
            business_day=u.business_day,
            party_size=u.party_size,
            title_id=u.title_id,
            title_name=titles.get(u.title_id) if u.title_id else None,
            note=u.note,
            staff_name=staff.get(u.staff_id) if u.staff_id else None,
            created_at=u.created_at,
            deletable=deletable(u.staff_id, u.created_at),
            delete_minutes=minutes,
        )
        for u in unmet
    ] + [
        RegistrationOut(
            id=c.id,
            kind="CHURN",
            sub_kind=c.reason,
            source="STAFF",
            business_day=c.business_day,
            party_size=None,
            title_id=None,
            title_name=None,
            note=c.note,
            staff_name=staff.get(c.staff_id),
            created_at=c.created_at,
            deletable=deletable(c.staff_id, c.created_at),
            delete_minutes=minutes,
        )
        for c in churn
    ]
    out.sort(key=lambda r: r.created_at, reverse=True)
    return out


async def _load_range(
    session: AsyncSession, start: date, end: date
) -> tuple[list[UnmetDemand], list[ChurnRecord]]:
    store = current_store_id()
    unmet = list(
        await session.scalars(
            select(UnmetDemand).where(
                UnmetDemand.store_id == store, UnmetDemand.business_day.between(start, end)
            )
        )
    )
    churn = list(
        await session.scalars(
            select(ChurnRecord).where(
                ChurnRecord.store_id == store, ChurnRecord.business_day.between(start, end)
            )
        )
    )
    return unmet, churn


async def list_day(
    session: AsyncSession, day: date | None, *, viewer: Principal
) -> list[RegistrationOut]:
    day = day or await str_service.business_day(session)
    unmet, churn = await _load_range(session, day, day)
    return await _outs(session, unmet, churn, viewer)


async def create(
    session: AsyncSession, data: RegistrationIn, *, actor: Principal
) -> RegistrationOut:
    day = await str_service.business_day(session)
    now = clock.now()
    if data.kind == "UNMET":
        u = data.unmet
        assert u is not None
        if u.title_id and not await gam.title_names(session, [u.title_id]):
            raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
        row = UnmetDemand(
            id=new_id(),
            store_id=current_store_id(),
            kind=u.kind,
            source=SRC_STAFF,
            business_day=day,
            party_size=u.party_size if u.kind == "TABLE_FULL" else None,
            title_id=u.title_id if u.kind == "GAME_UNAVAILABLE" else None,
            note=u.note or None,
            staff_id=actor.staff_id,
            created_at=now,
        )
        session.add(row)
        await session.flush()
        return (await _outs(session, [row], [], actor))[0]
    c = data.churn
    assert c is not None
    if c.reason not in (await get_settings(session)).churn_reasons:
        raise AppError("OPS_CHURN_REASON", "流失原因不在选项里")
    rec = ChurnRecord(
        id=new_id(),
        store_id=current_store_id(),
        business_day=day,
        reason=c.reason,
        note=c.note or None,
        staff_id=actor.staff_id,  # type: ignore[arg-type]
        created_at=now,
    )
    session.add(rec)
    await session.flush()
    return (await _outs(session, [], [rec], actor))[0]


async def remove(session: AsyncSession, kind: str, rid: uuid.UUID, *, actor: Principal) -> None:
    model = UnmetDemand if kind == "UNMET" else ChurnRecord
    row = await session.get(model, rid, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("OPS_REGISTRATION_NOT_FOUND", "登记不存在")
    if row.staff_id is None or row.staff_id != actor.staff_id:
        raise Forbidden("OPS_NOT_REGISTRANT", "只能删除自己的登记")
    minutes = (await get_settings(session)).registration_delete_minutes
    if minutes <= 0:
        raise Conflict(
            "OPS_REGISTRATION_LOCKED",
            "登记不允许删除",
            details={"limit": minutes},
        )
    if clock.now() - row.created_at > timedelta(minutes=minutes):
        raise Conflict(
            "OPS_REGISTRATION_LOCKED",
            f"登记超过 {minutes} 分钟，不能删除",
            details={"limit": minutes},
        )
    await session.execute(delete(model).where(model.id == rid))


async def want(session: AsyncSession, data: WantIn, *, actor: Principal) -> WantOut:
    """顾客在 C-03 点"想玩"：没有在架库存时记一条未满足需求。"""
    if not await gam.title_names(session, [data.title_id], listed_only=True):
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    if (await gam.available_counts(session, [data.title_id])).get(data.title_id, 0) > 0:
        raise Conflict("OPS_GAME_AVAILABLE", "这款现在有在架的，可以直接找店员拿")
    day = await str_service.business_day(session)
    stmt = select(UnmetDemand.id).where(
        UnmetDemand.source == SRC_USER,
        UnmetDemand.user_id == actor.user_id,
        UnmetDemand.title_id == data.title_id,
        UnmetDemand.business_day == day,
    )
    if (await session.execute(stmt)).first():
        return WantOut(existing=True)
    row = UnmetDemand(
        id=new_id(),
        store_id=current_store_id(),
        kind="GAME_UNAVAILABLE",
        source=SRC_USER,
        business_day=day,
        title_id=data.title_id,
        user_id=actor.user_id,
        created_at=clock.now(),
    )
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:  # 并发重复点击
        return WantOut(existing=True)
    return WantOut(existing=False)


def _count(pairs: list[tuple[str, str]]) -> list[CountRow]:
    c = Counter(pairs)
    return [CountRow(key=k, label=lbl, count=n) for (k, lbl), n in c.most_common()]


async def summary(
    session: AsyncSession, start: date, end: date, *, viewer: Principal
) -> RegistrationSummary:
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise AppError("OPS_RANGE", f"日期区间不对（最长 {MAX_RANGE_DAYS} 天）")
    unmet, churn = await _load_range(session, start, end)
    rows = await _outs(session, unmet, churn, None)
    games = [r for r in rows if r.kind == "UNMET" and r.title_id]
    kinds = await dicts.labels(session, "ops.unmet_kind")
    return RegistrationSummary(
        rows=rows,
        unmet_by_kind=_count([(u.kind, kinds.get(u.kind, u.kind)) for u in unmet]),
        unmet_by_title=_count([(str(r.title_id), r.title_name or "（已删除）") for r in games])[
            :20
        ],
        churn_by_reason=_count([(c.reason, c.reason) for c in churn]),
        table_full_people=sum(u.party_size or 0 for u in unmet if u.kind == "TABLE_FULL"),
    )
