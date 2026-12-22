"""顾客评分（S16，GAM-15）：玩过才能打分；每人每款一个分，可改可撤销；注销时删除。

"玩过"：本人当前绑定的玩家所在的桌位会话里有该作品的在桌记录（更正类不算），
或本人参与过该作品的对局记录（未删除）。评分是用户自填，只作参考，不进经营指标。
"""

import uuid
from datetime import timedelta

from sqlalchemy import delete, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import (
    END_CORRECTED,
    GameCopy,
    GameEdition,
    GameMatch,
    GameTitle,
    MatchParticipant,
    TablePlacement,
    TitleRating,
)
from app.gam.schemas import RatePrompt
from app.gam.service.catalog import briefs
from app.gam.service.settings import get_settings
from app.plt.service import events
from app.ses import service as ses


async def _placed_titles(
    session: AsyncSession, table_session_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    if not table_session_ids:
        return set()
    rows = await session.scalars(
        select(GameEdition.title_id)
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .join(TablePlacement, TablePlacement.copy_id == GameCopy.asset_id)
        .where(
            TablePlacement.table_session_id.in_(table_session_ids),
            or_(TablePlacement.end_reason.is_(None), TablePlacement.end_reason != END_CORRECTED),
        )
        .distinct()
    )
    return set(rows)


async def played_titles(session: AsyncSession, user_id: uuid.UUID) -> set[uuid.UUID]:
    """本人玩过的作品。"""
    seats = await ses.user_seats(session, user_id)
    out = await _placed_titles(session, list({b.table_session_id for b in seats}))
    rows = await session.scalars(
        select(GameMatch.title_id)
        .join(MatchParticipant, MatchParticipant.match_id == GameMatch.id)
        .where(
            GameMatch.store_id == current_store_id(),
            GameMatch.deleted_at.is_(None),
            MatchParticipant.user_id == user_id,
        )
        .distinct()
    )
    return out | set(rows)


async def can_rate(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> bool:
    return title_id in await played_titles(session, user_id)


async def my_rating(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> int | None:
    return await session.scalar(
        select(TitleRating.stars).where(
            TitleRating.store_id == current_store_id(),
            TitleRating.user_id == user_id,
            TitleRating.title_id == title_id,
        )
    )


async def rate(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID, stars: int) -> None:
    title = await session.get(GameTitle, title_id)
    if title is None or title.store_id != current_store_id() or not title.listed:
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    if not await can_rate(session, user_id, title_id):
        raise AppError("GAM_RATING_NOT_PLAYED", "玩过才能打分")
    now = clock.now()
    stmt = insert(TitleRating).values(
        id=new_id(),
        store_id=current_store_id(),
        title_id=title_id,
        user_id=user_id,
        stars=stars,
        updated_at=now,
    )
    inserted = await session.scalar(
        stmt.on_conflict_do_update(
            index_elements=["store_id", "title_id", "user_id"],
            set_={"stars": stars, "updated_at": now},
        ).returning(literal_column("xmax = 0"))
    )
    if inserted:  # 新打分（改分不发）；撤销后重打也会发，由订阅方按来源键去重（S18）
        await events.publish(
            session,
            "TITLE_RATED",
            {"user_id": str(user_id), "title_id": str(title_id)},
            entity_refs={"user_id": str(user_id), "title_id": str(title_id)},
            actor=Principal(actor_type="USER", actor_id=str(user_id), user_id=user_id),
            source_type="USER_REPORTED",
        )


async def rated_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    """本人当前打过分的作品数（S18 徽章）。"""
    return (
        await session.scalar(
            select(func.count()).where(
                TitleRating.store_id == current_store_id(), TitleRating.user_id == user_id
            )
        )
        or 0
    )


async def unrate(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> None:
    await session.execute(
        delete(TitleRating).where(
            TitleRating.store_id == current_store_id(),
            TitleRating.user_id == user_id,
            TitleRating.title_id == title_id,
        )
    )


async def rate_prompt(session: AsyncSession, user_id: uuid.UUID) -> RatePrompt:
    """结账后打分候选：本人最近一次（设置的时限内）结束的桌位会话里在桌过、还没打分的作品。"""
    hours = (await get_settings(session)).rate_prompt_hours
    if hours == 0:  # 不询问
        return RatePrompt()
    since = clock.now() - timedelta(hours=hours)
    ended = [b for b in await ses.user_seats(session, user_id) if b.end_at and b.end_at >= since]
    if not ended:
        return RatePrompt()
    latest = max(ended, key=lambda b: b.end_at or since)
    title_ids = await _placed_titles(session, [latest.table_session_id])
    rated = set(
        await session.scalars(
            select(TitleRating.title_id).where(
                TitleRating.store_id == current_store_id(), TitleRating.user_id == user_id
            )
        )
    )
    todo = title_ids - rated
    if not todo:
        return RatePrompt(table_session_id=latest.table_session_id)
    rows = list(
        await session.scalars(
            select(GameTitle)
            .where(GameTitle.id.in_(todo), GameTitle.listed.is_(True))
            .order_by(GameTitle.code)
        )
    )
    return RatePrompt(table_session_id=latest.table_session_id, titles=await briefs(session, rows))


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销时删除本人评分（privacy.md）。"""
    await session.execute(delete(TitleRating).where(TitleRating.user_id == user_id))
