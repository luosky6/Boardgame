"""价格版本与节假日日历（billing-rules §2.1，S5a spec §4.1）。"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import date, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit
from app.str import service as str_service
from app.txn.models import DRAFT, PUBLISHED, RETIRED, Holiday, PricingVersion
from app.txn.pricing import HOLIDAY, WORKDAY, PricingConfig, day_type_of
from app.txn.schemas import (
    HolidayItem,
    HolidaysIn,
    PricingVersionIn,
    PricingVersionOut,
    PricingVersionUpdate,
    PublicOvertime,
    PublicPriceRow,
    PublicPrices,
    PublicRate,
    PublishIn,
)


def _out(v: PricingVersion) -> PricingVersionOut:
    return PricingVersionOut.model_validate(v)


async def _load(
    session: AsyncSession, version_id: uuid.UUID, *, lock: bool = False
) -> PricingVersion:
    stmt = select(PricingVersion).where(
        PricingVersion.id == version_id, PricingVersion.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    v = (await session.execute(stmt)).scalar_one_or_none()
    if v is None:
        raise NotFound("TXN_PRICING_NOT_FOUND", "价格版本不存在")
    return v


async def list_versions(session: AsyncSession) -> list[PricingVersionOut]:
    rows = await session.execute(
        select(PricingVersion)
        .where(PricingVersion.store_id == current_store_id())
        .order_by(PricingVersion.version_no.desc())
    )
    versions = [_out(v) for v in rows.scalars()]
    # 截止时间按下一个已发布版本推算，修复前留下的断档也显示正确（S40 spec §2）
    until = _until([v for v in versions if v.status == PUBLISHED])
    return [
        v.model_copy(update={"effective_to": until[v.id]}) if v.id in until else v for v in versions
    ]


def _until(
    published: Sequence[PricingVersion | PricingVersionOut],
) -> dict[uuid.UUID, datetime | None]:
    """每个已发布版本用到下一个已发布版本生效为止；最后一个没有截止。"""
    rows = sorted(
        ((v.effective_from, v.id) for v in published if v.effective_from is not None),
        key=lambda x: x[0],
    )
    ends: list[datetime | None] = [at for at, _ in rows[1:]]
    return {vid: end for (_, vid), end in zip(rows, [*ends, None], strict=False)}


async def _lock_versions(session: AsyncSession, store: uuid.UUID) -> None:
    """同店的新建、发布、停用排队执行（咨询锁，事务结束释放）。"""
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"txn.pricing:{store}"))))


async def _audit(
    session: AsyncSession,
    actor: Principal,
    action: str,
    v: PricingVersion,
    before: dict[str, object] | None = None,
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type="pricing_version",
        target_id=v.id,
        before=before,
        after=_out(v).model_dump(mode="json"),
    )


async def create_version(
    session: AsyncSession, data: PricingVersionIn, *, actor: Principal
) -> PricingVersionOut:
    store = current_store_id()
    await _lock_versions(session, store)  # 同店版本号递增
    last = await session.scalar(
        select(func.max(PricingVersion.version_no)).where(PricingVersion.store_id == store)
    )
    v = PricingVersion(
        id=new_id(),
        store_id=store,
        version_no=(last or 0) + 1,
        name=data.name,
        config=data.config.model_dump(mode="json"),
        status=DRAFT,
        created_at=clock.now(),
    )
    session.add(v)
    await session.flush()
    await _audit(session, actor, "txn.pricing.create", v)
    return _out(v)


async def type_priced(session: AsyncSession, type_id: uuid.UUID) -> bool:
    """桌型在现行价格和以后生效的已发布价格里都有单价（S44）。还没发布过价格时不检查。"""
    rows = await session.scalars(
        select(PricingVersion).where(
            PricingVersion.store_id == current_store_id(), PricingVersion.status == PUBLISHED
        )
    )
    versions = {v.id: v for v in rows}
    now = clock.now()
    return all(
        not PricingConfig.model_validate(versions[vid].config).missing([str(type_id)])
        for vid, end in _until(list(versions.values())).items()
        if end is None or end > now
    )


async def update_version(
    session: AsyncSession, version_id: uuid.UUID, data: PricingVersionUpdate, *, actor: Principal
) -> PricingVersionOut:
    v = await _load(session, version_id, lock=True)
    if v.status != DRAFT:
        raise Conflict("TXN_PRICING_PUBLISHED", "已发布的价格版本不能修改，请复制成新草稿")
    if v.version != data.version:
        raise Conflict("TXN_VERSION_CONFLICT", "价格版本已被他人修改，请刷新后重试")
    before = _out(v).model_dump(mode="json")
    v.name = data.name
    v.config = data.config.model_dump(mode="json")
    v.version += 1
    await session.flush()
    await _audit(session, actor, "txn.pricing.update", v, before)
    return _out(v)


async def copy_version(
    session: AsyncSession, version_id: uuid.UUID, *, actor: Principal
) -> PricingVersionOut:
    v = await _load(session, version_id)
    data = PricingVersionIn(
        name=f"{v.name}（副本）"[:64], config=PricingConfig.model_validate(v.config)
    )
    return await create_version(session, data, actor=actor)


async def publish_version(
    session: AsyncSession,
    version_id: uuid.UUID,
    data: PublishIn,
    *,
    actor: Principal,
    allow_past: bool = False,
) -> PricingVersionOut:
    """发布草稿。allow_past 只给种子数据用（演示环境里已在计时的玩家也有价格），接口不开放。"""
    store = current_store_id()
    await _lock_versions(session, store)
    v = await _load(session, version_id, lock=True)
    if v.status != DRAFT:
        raise Conflict("TXN_PRICING_PUBLISHED", "只有草稿可以发布")
    if v.version != data.version:
        raise Conflict("TXN_VERSION_CONFLICT", "价格版本已被他人修改，请刷新后重试")
    start = clock.ensure_utc(data.effective_from)
    if not allow_past and start < clock.now().replace(second=0, microsecond=0):
        raise AppError("TXN_EFFECTIVE_IN_PAST", "生效时间不能早于现在")
    config = PricingConfig.model_validate(v.config)
    types = [str(t.id) for t in await str_service.list_table_types(session)]
    missing = config.missing(types)
    if missing:
        raise AppError(
            "TXN_PRICING_INCOMPLETE",
            "还有桌型没有设置单价",
            details={"missing": [{"day_type": d, "table_type_id": t} for d, t in missing]},
        )
    await _check_latest(session, store, start)
    before = _out(v).model_dump(mode="json")
    v.status = PUBLISHED
    v.effective_from = start
    v.effective_to = None
    v.published_by = actor.staff_id
    v.version += 1
    await session.flush()
    await _relink(session, store)
    await _audit(session, actor, "txn.pricing.publish", v, before)
    return _out(v)


async def _published(session: AsyncSession, store: uuid.UUID) -> list[PricingVersion]:
    rows = await session.execute(
        select(PricingVersion)
        .where(PricingVersion.store_id == store, PricingVersion.status == PUBLISHED)
        .with_for_update()
    )
    return list(rows.scalars())


async def _check_latest(session: AsyncSession, store: uuid.UUID, start: datetime) -> None:
    """新版本必须比所有已发布的版本晚生效。"""
    for other in await _published(session, store):
        if other.effective_from is not None and other.effective_from >= start:
            raise Conflict(
                "TXN_PRICING_OVERLAP", "已有更晚生效的价格版本，请先停用它或选择更晚的生效时间"
            )


async def _relink(session: AsyncSession, store: uuid.UUID) -> None:
    """发布或停用后重算截止时间，已发布的版本首尾相接（S40 spec §2）。"""
    rows = await _published(session, store)
    until = _until(rows)
    for v in rows:
        if v.effective_to != until[v.id]:
            v.effective_to = until[v.id]
            v.version += 1
    await session.flush()


async def retire_version(
    session: AsyncSession, version_id: uuid.UUID, *, actor: Principal
) -> PricingVersionOut:
    """停用还没生效的版本，前一版接着用（已生效的由新版本自然结束）。"""
    store = current_store_id()
    await _lock_versions(session, store)
    v = await _load(session, version_id, lock=True)
    if v.status == RETIRED:
        return _out(v)
    if v.status == DRAFT:
        raise Conflict("TXN_PRICING_DRAFT", "草稿还没有发布，不需要停用")
    if v.effective_from is not None and v.effective_from <= clock.now():
        raise Conflict("TXN_PRICING_IN_EFFECT", "已生效的价格版本不能停用，请发布新版本替代")
    before = _out(v).model_dump(mode="json")
    v.status = RETIRED
    v.version += 1
    await session.flush()
    await _relink(session, store)
    await _audit(session, actor, "txn.pricing.retire", v, before)
    return _out(v)


async def version_at(session: AsyncSession, at: datetime) -> tuple[uuid.UUID, PricingConfig] | None:
    """某一时刻生效的价格版本（玩家按开始计时的时刻选版本，billing-rules §1）。

    取已发布、生效时间不晚于这一刻的最近一版。停用只能在生效前，停用的版本不参与（S40）。
    """
    v = (
        await session.execute(
            select(PricingVersion)
            .where(
                PricingVersion.store_id == current_store_id(),
                PricingVersion.status == PUBLISHED,
                PricingVersion.effective_from <= at,
            )
            .order_by(PricingVersion.effective_from.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if v is None:
        return None
    return v.id, PricingConfig.model_validate(v.config)


async def ensure_tables_priced(
    session: AsyncSession, table_ids: Iterable[uuid.UUID], *, started_at: datetime, seat: str | None
) -> None:
    """玩家按开始时刻选价格版本，那一版要有这些桌的桌型单价，否则以后没法结账（S44）。

    seat 是已经在玩的玩家编号（换桌、改开始时间），None 表示正要入桌。
    那一刻还没有任何价格版本时不检查，和以前一样到结账时提示先发布价格。
    """
    found = await version_at(session, started_at)
    if found is None:
        return
    for table_id in table_ids:
        table = await str_service.get_table(session, table_id)
        if not found[1].missing([str(table.table_type_id)]):
            continue
        if seat is None:
            raise Conflict(
                "TXN_TABLE_NOT_PRICED",
                f"{table.code} 的桌型在现行价格里没有单价，请店长先发布包含它的价格",
                details={"table": table.code},
            )
        raise Conflict(
            "TXN_START_NOT_PRICED",
            f"{seat} 开始计时时用的价格里没有 {table.code} 的桌型，这样改会没法结账",
            details={"seat": seat, "table": table.code},
        )


# ---------- 节假日 ----------


async def list_holidays(session: AsyncSession, year: int) -> list[HolidayItem]:
    rows = await session.execute(
        select(Holiday)
        .where(
            Holiday.store_id == current_store_id(),
            Holiday.day >= date(year, 1, 1),
            Holiday.day <= date(year, 12, 31),
        )
        .order_by(Holiday.day)
    )
    return [HolidayItem(day=h.day, day_type=h.day_type, note=h.note) for h in rows.scalars()]  # type: ignore[arg-type]


async def replace_holidays(
    session: AsyncSession, data: HolidaysIn, *, actor: Principal
) -> list[HolidayItem]:
    days = [i.day for i in data.items]
    if any(d.year != data.year for d in days):
        raise AppError("TXN_HOLIDAY_YEAR", "只能包含该年的日期")
    if len(set(days)) != len(days):
        raise AppError("TXN_HOLIDAY_DUPLICATE", "日期重复")
    store = current_store_id()
    before = [i.model_dump(mode="json") for i in await list_holidays(session, data.year)]
    await session.execute(
        delete(Holiday).where(
            Holiday.store_id == store,
            Holiday.day >= date(data.year, 1, 1),
            Holiday.day <= date(data.year, 12, 31),
        )
    )
    for i in data.items:
        session.add(
            Holiday(id=new_id(), store_id=store, day=i.day, day_type=i.day_type, note=i.note)
        )
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="txn.holiday.replace",
        target_type="holiday_year",
        target_id=str(data.year),
        before={"items": before},
        after={"items": [i.model_dump(mode="json") for i in data.items]},
    )
    return await list_holidays(session, data.year)


async def holidays_between(session: AsyncSession, start: date, end: date) -> dict[date, str]:
    rows = await session.execute(
        select(Holiday.day, Holiday.day_type).where(
            Holiday.store_id == current_store_id(), Holiday.day >= start, Holiday.day <= end
        )
    )
    return {d: t for d, t in rows.all()}


async def public_prices(session: AsyncSession) -> PublicPrices | None:
    """当前生效的桌费，给桌游助手公开显示（S26，RUL-08）。没有生效的价格版本时返回空。"""
    found = await version_at(session, clock.now())
    if found is None:
        return None
    conf = found[1]
    day = await str_service.business_day(session)

    def rate(day_type: str, type_id: uuid.UUID) -> PublicRate | None:
        r = conf.rate(day_type, str(type_id))
        return PublicRate(hourly_fen=r.hourly_fen, cap_fen=r.cap_fen) if r else None

    rows = [
        PublicPriceRow(table_type=t.name, workday=rate(WORKDAY, t.id), holiday=rate(HOLIDAY, t.id))
        for t in await str_service.list_table_types(session)
    ]
    over = conf.overtime
    return PublicPrices(
        today=day_type_of(day, await holidays_between(session, day, day)),  # type: ignore[arg-type]
        rows=[r for r in rows if r.workday or r.holiday],
        start_minutes=conf.start_minutes,
        overtime=None
        if over.mode == "NONE"
        else PublicOvertime(
            mode=over.mode, fen=over.hourly_fen if over.mode == "HOURLY" else over.fixed_fen
        ),
    )
