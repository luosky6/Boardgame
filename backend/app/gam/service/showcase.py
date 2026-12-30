"""桌游库首页（S16，GAM-14）：即将到店、最新到店、首页展示策略与设置。

首页展示的排序都只算已上架、已到店的作品，同分按作品编号（spec §3.1）：
- PLAYS 游玩次数：周期内出现过该作品在桌记录的桌位会话数（更正类不算）
  + 周期内没有关联桌位会话的对局记录数；
- POPULAR 人气：周期内想玩加入数 × 权重（默认 2）+ 游玩次数；
- RATING 评分：评分人数达到下限（gam.settings，默认 3）的按平均分降序，同分按人数降序；
- MANUAL 店长手动：只显示所选。非手动策略时所选排最前，其余按策略补满。
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import ColumnElement, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.gam.models import (
    ARRIVED,
    END_CORRECTED,
    IN_TRANSIT,
    UPCOMING,
    GameCopy,
    GameEdition,
    GameMatch,
    GameTitle,
    TablePlacement,
    Wishlist,
)
from app.gam.schemas import LibraryHome, Showcase, ShowcaseItem, ShowcaseSettings, TitleBrief
from app.gam.service.catalog import (
    available_counts,
    briefs,
    rating_summaries,
    today,
)
from app.plt.service import audit, config

SETTINGS_KEY = "gam.showcase"
NEW_ARRIVALS_MAX = 10


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> ShowcaseSettings:
    value = await config.get(session, SETTINGS_KEY)
    return ShowcaseSettings.model_validate(value) if value else ShowcaseSettings()


async def put_settings(
    session: AsyncSession, data: ShowcaseSettings, *, actor: Principal
) -> ShowcaseSettings:
    data.manual_ids = list(dict.fromkeys(data.manual_ids))  # 去重保序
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
        action="gam.showcase.settings",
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
        ShowcaseSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 统计 ----------


def _visible() -> tuple[ColumnElement[bool], ...]:
    """顾客可见：本店、已上架、已到店。"""
    return (
        GameTitle.store_id == current_store_id(),
        GameTitle.listed.is_(True),
        GameTitle.arrival_status == ARRIVED,
    )


async def play_counts(session: AsyncSession, since: datetime) -> dict[uuid.UUID, int]:
    """周期内每个作品的游玩次数（在桌会话数 + 无桌位会话的对局数）。"""
    out: dict[uuid.UUID, int] = {}
    rows = await session.execute(
        select(GameEdition.title_id, func.count(func.distinct(TablePlacement.table_session_id)))
        .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .where(
            TablePlacement.store_id == current_store_id(),
            TablePlacement.placed_at >= since,
            or_(TablePlacement.end_reason.is_(None), TablePlacement.end_reason != END_CORRECTED),
        )
        .group_by(GameEdition.title_id)
    )
    for tid, n in rows.tuples():
        out[tid] = n
    first_day = since.astimezone(clock.DISPLAY_TZ).date()
    rows = await session.execute(
        select(GameMatch.title_id, func.count())
        .where(
            GameMatch.store_id == current_store_id(),
            GameMatch.table_session_id.is_(None),
            GameMatch.deleted_at.is_(None),
            GameMatch.business_day >= first_day,
        )
        .group_by(GameMatch.title_id)
    )
    for tid, n in rows.tuples():
        out[tid] = out.get(tid, 0) + n
    return out


async def wish_adds(session: AsyncSession, since: datetime) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(Wishlist.title_id, func.count())
        .where(Wishlist.store_id == current_store_id(), Wishlist.created_at >= since)
        .group_by(Wishlist.title_id)
    )
    return {tid: n for tid, n in rows.tuples()}


async def wisher_counts(session: AsyncSession, title_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """当前想玩人数。"""
    if not title_ids:
        return {}
    rows = await session.execute(
        select(Wishlist.title_id, func.count())
        .where(Wishlist.store_id == current_store_id(), Wishlist.title_id.in_(title_ids))
        .group_by(Wishlist.title_id)
    )
    return {tid: n for tid, n in rows.tuples()}


async def _visible_titles(
    session: AsyncSession, ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, GameTitle]:
    stmt = select(GameTitle).where(*_visible())
    if ids is not None:
        if not ids:
            return {}
        stmt = stmt.where(GameTitle.id.in_(ids))
    return {t.id: t for t in await session.scalars(stmt)}


async def showcase(session: AsyncSession, settings: ShowcaseSettings) -> Showcase:
    since = clock.now() - timedelta(days=settings.window_days)
    pinned = list(dict.fromkeys(settings.manual_ids))
    visible = await _visible_titles(session)
    plays = await play_counts(session, since)
    ranked: list[uuid.UUID] = []
    if settings.strategy == "PLAYS":
        ranked = sorted(
            (tid for tid in visible if plays.get(tid, 0) > 0),
            key=lambda tid: (-plays[tid], visible[tid].code),
        )
    elif settings.strategy == "POPULAR":
        adds = await wish_adds(session, since)
        weight = settings.wish_weight
        score = {tid: adds.get(tid, 0) * weight + plays.get(tid, 0) for tid in visible}
        ranked = sorted(
            (tid for tid, n in score.items() if n > 0),
            key=lambda tid: (-score[tid], visible[tid].code),
        )
    elif settings.strategy == "RATING":
        ratings = await rating_summaries(session, list(visible))
        ranked = sorted(
            (tid for tid, r in ratings.items() if r.avg is not None),
            key=lambda tid: (-(ratings[tid].avg or 0), -ratings[tid].count, visible[tid].code),
        )
    chosen = [tid for tid in pinned if tid in visible]
    if settings.strategy != "MANUAL":
        chosen += [tid for tid in ranked if tid not in chosen]
    chosen = chosen[: settings.count]
    rows = [visible[tid] for tid in chosen]
    wishers = await wisher_counts(session, chosen)
    pinned_set = set(pinned)
    items = [
        ShowcaseItem(
            title=b,
            pinned=b.id in pinned_set,
            plays=plays.get(b.id, 0),
            wishers=wishers.get(b.id, 0),
        )
        for b in await briefs(session, rows)
    ]
    return Showcase(strategy=settings.strategy, window_days=settings.window_days, items=items)


# ---------- 首页 ----------


async def upcoming(session: AsyncSession) -> list[TitleBrief]:
    """即将到店：在路上在前，再按预计发货日期升序（未填排最后）。"""
    rows = list(
        await session.scalars(
            select(GameTitle)
            .where(
                GameTitle.store_id == current_store_id(),
                GameTitle.listed.is_(True),
                GameTitle.arrival_status.in_(UPCOMING),
            )
            .order_by(
                case((GameTitle.arrival_status == IN_TRANSIT, 0), else_=1),
                GameTitle.ship_on.asc().nulls_last(),
                GameTitle.code,
            )
        )
    )
    return await briefs(session, rows)


async def new_arrivals(session: AsyncSession, days: int, on: date) -> list[TitleBrief]:
    rows = list(
        await session.scalars(
            select(GameTitle)
            .where(*_visible(), GameTitle.arrived_on > on - timedelta(days=days))
            .order_by(GameTitle.arrived_on.desc(), GameTitle.code)
            .limit(NEW_ARRIVALS_MAX)
        )
    )
    return await briefs(session, rows)


async def library_home(session: AsyncSession) -> LibraryHome:
    settings = await get_settings(session)
    ids = list(await session.scalars(select(GameTitle.id).where(*_visible())))
    counts = await available_counts(session, ids)
    featured = await showcase(session, settings)
    available = [tid for tid in ids if counts.get(tid, 0) > 0]
    fallback: list[TitleBrief] = []
    if not featured.items and available:
        rows = await session.scalars(
            select(GameTitle)
            .where(*_visible(), GameTitle.id.in_(available))
            .order_by(GameTitle.code)
            .limit(min(settings.count, 6))
        )
        fallback = await briefs(session, list(rows))
    return LibraryHome(
        upcoming=await upcoming(session),
        new_arrivals=await new_arrivals(session, settings.new_days, today()),
        showcase=featured,
        available_titles=fallback,
        total_titles=len(ids),
        total_available=len(available),
    )
