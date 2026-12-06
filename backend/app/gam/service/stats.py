"""GAM 给 DAT 的只读统计接口（S9a spec §6）：只查本模块的表，不含个人资料。"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.gam.models import (
    END_CORRECTED,
    INSPECTION,
    MAINTENANCE,
    MECHANIC,
    RETIRED,
    Asset,
    GameCopy,
    GameEdition,
    GameTitle,
    TablePlacement,
    TitleTerm,
    VocabularyTerm,
)

# 可用库存：不在检查、维修、报废中的（metrics §5）
UNAVAILABLE = (INSPECTION, MAINTENANCE, RETIRED)


@dataclass(frozen=True)
class PlacementStat:
    copy_id: uuid.UUID
    title_id: uuid.UUID
    table_session_id: uuid.UUID
    placed_at: datetime
    ended_at: datetime | None


@dataclass(frozen=True)
class CopyStat:
    copy_id: uuid.UUID
    code: str
    title_id: uuid.UUID
    title_name: str


async def stat_placements(session: AsyncSession, t0: datetime, t1: datetime) -> list[PlacementStat]:
    """开始时间落在 [t0, t1) 的在桌记录（修正类的记录不计，metrics §5）。"""
    rows = await session.execute(
        select(
            TablePlacement.copy_id,
            GameEdition.title_id,
            TablePlacement.table_session_id,
            TablePlacement.placed_at,
            TablePlacement.ended_at,
            TablePlacement.end_reason,
        )
        .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .where(
            TablePlacement.store_id == current_store_id(),
            TablePlacement.placed_at >= t0,
            TablePlacement.placed_at < t1,
        )
    )
    return [
        PlacementStat(cid, tid, sid, at, end)
        for cid, tid, sid, at, end, reason in rows.all()
        if reason != END_CORRECTED
    ]


async def sessions_with_placements(
    session: AsyncSession, table_session_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """有至少一条在桌记录的桌位会话（在桌记录覆盖率用）。"""
    if not table_session_ids:
        return set()
    rows = await session.scalars(
        select(TablePlacement.table_session_id)
        .where(TablePlacement.table_session_id.in_(table_session_ids))
        .distinct()
    )
    return set(rows)


async def available_copies(session: AsyncSession) -> list[CopyStat]:
    rows = await session.execute(
        select(Asset.id, Asset.code, GameTitle.id, GameTitle.name)
        .join(GameCopy, GameCopy.asset_id == Asset.id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(Asset.store_id == current_store_id(), GameCopy.status.not_in(UNAVAILABLE))
        .order_by(Asset.code)
    )
    return [CopyStat(*r) for r in rows.all()]


async def last_placed_at(
    session: AsyncSession, copy_ids: list[uuid.UUID], before: datetime
) -> dict[uuid.UUID, datetime]:
    """每盒在 before 之前最近一次上桌的时间；从没上过桌的不返回。"""
    if not copy_ids:
        return {}
    rows = await session.execute(
        select(TablePlacement.copy_id, func.max(TablePlacement.placed_at))
        .where(TablePlacement.copy_id.in_(copy_ids), TablePlacement.placed_at < before)
        .group_by(TablePlacement.copy_id)
    )
    return {cid: at for cid, at in rows.all()}


# ---------- 个人数据（S9b） ----------


@dataclass(frozen=True)
class TitleProfile:
    title_id: uuid.UUID
    name: str
    difficulty: int
    mechanics: tuple[str, ...]


async def placements_for_sessions(
    session: AsyncSession, table_session_ids: list[uuid.UUID]
) -> list[PlacementStat]:
    """这些桌位会话上的在桌记录（修正类的不计）。"""
    if not table_session_ids:
        return []
    rows = await session.execute(
        select(
            TablePlacement.copy_id,
            GameEdition.title_id,
            TablePlacement.table_session_id,
            TablePlacement.placed_at,
            TablePlacement.ended_at,
            TablePlacement.end_reason,
        )
        .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .where(TablePlacement.table_session_id.in_(table_session_ids))
    )
    return [
        PlacementStat(cid, tid, sid, at, end)
        for cid, tid, sid, at, end, reason in rows.all()
        if reason != END_CORRECTED
    ]


async def title_profiles(
    session: AsyncSession, title_ids: list[uuid.UUID]
) -> dict[uuid.UUID, TitleProfile]:
    """作品名、难度、机制名称（偏好推断用）。"""
    if not title_ids:
        return {}
    titles = await session.execute(
        select(GameTitle.id, GameTitle.name, GameTitle.difficulty).where(
            GameTitle.id.in_(title_ids)
        )
    )
    mech: dict[uuid.UUID, list[str]] = {}
    rows = await session.execute(
        select(TitleTerm.title_id, VocabularyTerm.name)
        .join(VocabularyTerm, VocabularyTerm.id == TitleTerm.term_id)
        .where(TitleTerm.title_id.in_(title_ids), VocabularyTerm.kind == MECHANIC)
        .order_by(VocabularyTerm.sort, VocabularyTerm.name)
    )
    for tid, name in rows.all():
        mech.setdefault(tid, []).append(name)
    return {
        tid: TitleProfile(tid, name, diff, tuple(mech.get(tid, [])))
        for tid, name, diff in titles.all()
    }


@dataclass(frozen=True)
class PlacementRow:
    table_session_id: uuid.UUID
    title_name: str
    copy_code: str
    placed_at: datetime
    ended_at: datetime | None
    end_reason: str | None


async def placement_export_rows(
    session: AsyncSession, t0: datetime, t1: datetime
) -> list[PlacementRow]:
    """导出用（S9c）：开始时间落在 [t0, t1) 的全部在桌记录，含结束原因（修正类也给出）。"""
    rows = await session.execute(
        select(
            TablePlacement.table_session_id,
            GameTitle.name,
            Asset.code,
            TablePlacement.placed_at,
            TablePlacement.ended_at,
            TablePlacement.end_reason,
        )
        .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
        .join(Asset, Asset.id == GameCopy.asset_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(
            TablePlacement.store_id == current_store_id(),
            TablePlacement.placed_at >= t0,
            TablePlacement.placed_at < t1,
        )
        .order_by(TablePlacement.placed_at)
    )
    return [PlacementRow(*r) for r in rows.all()]
