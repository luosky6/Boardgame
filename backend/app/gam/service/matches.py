"""对局记录（GAM-10，S13c spec §2）：顾客自愿填写，只在个人页面展示，仅作参考。

- 一起玩的人只能从本人当前所在桌位会话里已绑定的其他顾客中选（SES `tablemates`）。
- 展示名按对方的"允许出现在同伴列表"设置（IAM `companion_profiles`），否则显示"同桌顾客 座位号"。
- 不进入任何经营指标，不写审计。胜率、得分统计和排行只算有结算照片的（S35 §4.5，`_counted`）。
"""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import AppError, Conflict, Forbidden, NotFound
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
)
from app.gam.schemas import (
    MatchIn,
    MatchMate,
    MatchOptions,
    MatchOut,
    MatchStats,
    MatchTitle,
    MyMatches,
    MyResultIn,
    PlayOut,
    ScoreDetail,
    TitleCount,
)
from app.gam.service import match_photos
from app.gam.service.settings import get_settings
from app.iam import service as iam
from app.ses import service as ses
from app.str import service as str_service

LIST_MAX = 100
PLAYS_MAX, VISITS_MAX = 20, 200
TOP_N = 5


async def _mates(
    session: AsyncSession, user_id: uuid.UUID
) -> tuple[uuid.UUID | None, list[MatchMate]]:
    tm = await ses.tablemates(session, user_id)
    if tm is None:
        return None, []
    visible = await iam.companion_profiles(session, [m.user_id for m in tm.others])
    mates = [
        MatchMate(
            user_id=m.user_id,
            display=(visible[m.user_id].nickname or f"同桌顾客 {m.label}")
            if m.user_id in visible
            else f"同桌顾客 {m.label}",
        )
        for m in tm.others
    ]
    return tm.table_session_id, mates


async def options(session: AsyncSession, user_id: uuid.UUID) -> MatchOptions:
    ts_id, mates = await _mates(session, user_id)
    if ts_id is None:
        return MatchOptions(at_table=False, seat_id=None, titles=[], mates=[])
    rows = await session.execute(
        select(GameTitle.id, GameTitle.name)
        .join(GameEdition, GameEdition.title_id == GameTitle.id)
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .join(TablePlacement, TablePlacement.copy_id == GameCopy.asset_id)
        .where(TablePlacement.table_session_id == ts_id)
        .distinct()
    )
    titles = [MatchTitle(title_id=t, name=n) for t, n in rows.all()]
    here = await ses.get_active_seat(session, user_id)
    return MatchOptions(
        at_table=True, seat_id=here.seat_id if here else None, titles=titles, mates=mates
    )


async def _placed(
    session: AsyncSession, seat_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, GameTitle]]:
    """每位玩家待过的桌上登记过的桌游（更正类不算）：玩家 → 桌游版本 → 作品，后登记的在前。"""
    been = await ses.seat_sessions(session, seat_ids)
    rows = list(
        (
            await session.execute(
                select(TablePlacement.table_session_id, GameEdition.id, GameTitle)
                .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
                .join(GameEdition, GameEdition.id == GameCopy.edition_id)
                .join(GameTitle, GameTitle.id == GameEdition.title_id)
                .where(
                    TablePlacement.table_session_id.in_(set().union(*been.values())),
                    or_(
                        TablePlacement.end_reason.is_(None),
                        TablePlacement.end_reason != END_CORRECTED,
                    ),
                )
                .order_by(TablePlacement.placed_at.desc())
            )
        ).all()
    )
    return {
        seat_id: {e: t for ts_id, e, t in reversed(rows) if ts_id in ts_ids}
        for seat_id, ts_ids in been.items()
    }


async def plays(session: AsyncSession, user_id: uuid.UUID) -> list[PlayOut]:
    """玩过的桌游（S35 §4.4）：最近到店时桌上登记过的，可以继续登分。"""
    seats = sorted(
        await ses.user_seats(session, user_id), key=lambda b: b.started_at, reverse=True
    )[:VISITS_MAX]
    if not seats:
        return []
    ids = [b.seat_id for b in seats]
    placed = await _placed(session, ids)
    been = await ses.seat_sessions(session, ids)
    rows = await session.execute(
        select(GameMatch.table_session_id, GameMatch.title_id, func.count())
        .join(MatchParticipant, MatchParticipant.match_id == GameMatch.id)
        .where(
            MatchParticipant.user_id == user_id,
            GameMatch.table_session_id.in_(set().union(*been.values())),
            GameMatch.deleted_at.is_(None),
        )
        .group_by(GameMatch.table_session_id, GameMatch.title_id)
    )
    counts = {(ts_id, title_id): n for ts_id, title_id, n in rows.all()}
    here = await ses.get_active_seat(session, user_id)
    out = [
        PlayOut(
            seat_id=b.seat_id,
            business_day=b.business_day,
            current=here is not None and here.seat_id == b.seat_id,
            edition_id=edition_id,
            title_id=t.id,
            name=t.name,
            cover_url=t.cover_url,
            matches=sum(counts.get((ts_id, t.id), 0) for ts_id in been[b.seat_id]),
        )
        for b in seats
        for edition_id, t in reversed(placed[b.seat_id].items())
    ]
    return out[:PLAYS_MAX]


@dataclass(frozen=True)
class Visit:
    """一次到店，用玩家（seat）标识：换桌时玩家不变，桌位会话会变。"""

    business_day: date
    table_session_id: uuid.UUID
    current: bool  # 还在桌


async def visit(
    session: AsyncSession, user_id: uuid.UUID, seat_id: uuid.UUID, title_id: uuid.UUID
) -> Visit | None:
    """给那次到店登分（S35 §4.4）。

    不是本人的，或更早的到店桌上没登记过这款桌游时返回 None；今天和还在桌的不查登记。
    """
    seat = next((b for b in await ses.user_seats(session, user_id) if b.seat_id == seat_id), None)
    if seat is None:
        return None
    here = await ses.get_active_seat(session, user_id)
    current = here is not None and here.seat_id == seat_id
    if not current and seat.business_day != await str_service.business_day(session):
        placed = await _placed(session, [seat_id])
        if all(t.id != title_id for t in placed[seat_id].values()):
            return None
    return Visit(seat.business_day, seat.table_session_id, current)


async def record_scored(
    session: AsyncSession,
    user_id: uuid.UUID,
    data: MatchIn,
    *,
    sheet_id: uuid.UUID,
    detail: ScoreDetail,
    results: dict[uuid.UUID, tuple[int, str, int]],
) -> MatchOut:
    """用计分表算出的一局（S35）：同桌顾客的得分和胜负一起写上，对方可以改，也可以移出。
    results：同桌顾客 → （第几列，胜负，得分）；第一列（0）是记录人。

    人数、每日上限和谁能选，与自己填写的一样检查。
    """
    out = await record(session, user_id, data)
    m = await session.get_one(GameMatch, out.id)
    m.score_sheet_id, m.score_detail = sheet_id, detail.model_dump()
    for p in await session.scalars(
        select(MatchParticipant).where(MatchParticipant.match_id == m.id)
    ):
        if p.user_id in results:
            p.score_column, p.result, p.score = results[p.user_id]
        else:
            p.score_column = 0
    await session.flush()
    (out,) = await _outs(session, user_id, [m.id])
    return out


async def record(session: AsyncSession, user_id: uuid.UUID, data: MatchIn) -> MatchOut:
    store = current_store_id()
    now = clock.now()
    day = await str_service.business_day(session, now)
    title = await session.scalar(
        select(GameTitle).where(GameTitle.id == data.title_id, GameTitle.store_id == store)
    )
    if title is None:
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    then: Visit | None = None
    if data.seat_id is not None:
        then = await visit(session, user_id, data.seat_id, title.id)
        if then is None:
            raise Forbidden("GAM_MATCH_VISIT", "只能记自己那次到店玩过的桌游")
        day = then.business_day
    today_count = await session.scalar(
        select(func.count()).where(
            GameMatch.created_by == user_id,
            GameMatch.business_day == day,
            GameMatch.deleted_at.is_(None),
        )
    )
    limit = (await get_settings(session)).match_daily_max
    if (today_count or 0) >= limit:
        raise Conflict("GAM_MATCH_LIMIT", f"每天最多记 {limit} 局", details={"limit": limit})
    picked = list(dict.fromkeys(data.mates))
    ts_id, mates = await _mates(session, user_id) if picked else (None, [])
    if picked:
        if then is not None and not then.current:
            raise AppError("GAM_MATCH_PLAYERS", "离桌后不能再选同桌的顾客", status_code=422)
        allowed = {m.user_id for m in mates}
        if not set(picked) <= allowed:
            raise AppError("GAM_MATCH_PLAYERS", "只能选择当前同桌的顾客", status_code=422)
    if len(picked) + 1 > data.players:
        raise AppError("GAM_MATCH_PLAYERS", "人数少于选择的玩家", status_code=422)
    if then is not None:
        ts_id = then.table_session_id
    elif ts_id is None:
        tm = await ses.tablemates(session, user_id)
        ts_id = tm.table_session_id if tm else None
    m = GameMatch(
        id=new_id(),
        store_id=store,
        title_id=title.id,
        business_day=day,
        players=data.players,
        duration_minutes=data.duration_minutes,
        note=data.note or None,
        created_by=user_id,
        table_session_id=ts_id,
        created_at=now,
    )
    session.add(m)
    await session.flush()
    session.add(
        MatchParticipant(
            match_id=m.id, user_id=user_id, result=data.result, score=data.score, is_recorder=True
        )
    )
    for u in picked:
        session.add(
            MatchParticipant(match_id=m.id, user_id=u, result="NONE", score=None, is_recorder=False)
        )
    await session.flush()
    (out,) = await _outs(session, user_id, [m.id])
    return out


def _counted(detail: dict[str, Any] | None, p: MatchParticipant, *, photo: bool) -> bool:
    """这位玩家的成绩计不计入胜率、得分统计和排行：有结算照片，并且用计分表算的没有手动改过。"""
    if not photo:
        return False
    if detail is None:
        return True
    if p.score_column is None:
        return False
    ranks = [c["rank"] for c in detail["columns"]]
    rank, total = ranks[p.score_column], detail["columns"][p.score_column]["total"]
    result = "NONE" if rank is None else "LOSE"
    if rank == 1:
        result = "WIN" if ranks.count(1) == 1 else "DRAW"
    return p.score == total and p.result == result


async def _outs(
    session: AsyncSession, user_id: uuid.UUID, match_ids: list[uuid.UUID]
) -> list[MatchOut]:
    if not match_ids:
        return []
    rows = list(
        (
            await session.execute(
                select(GameMatch, GameTitle.name)
                .join(GameTitle, GameTitle.id == GameMatch.title_id)
                .where(GameMatch.id.in_(match_ids))
                .order_by(GameMatch.created_at.desc())
            )
        ).all()
    )
    parts = list(
        await session.scalars(
            select(MatchParticipant).where(MatchParticipant.match_id.in_(match_ids))
        )
    )
    mine = {p.match_id: p for p in parts if p.user_id == user_id}
    others: dict[uuid.UUID, list[uuid.UUID]] = {}
    for p in parts:
        if p.user_id != user_id:
            others.setdefault(p.match_id, []).append(p.user_id)
    visible = await iam.companion_profiles(session, [p.user_id for p in parts])
    photos = await match_photos.having(session, match_ids)

    def name(u: uuid.UUID) -> str:
        prof = visible.get(u)
        return (prof.nickname if prof else None) or "同桌顾客"

    out = []
    for m, title_name in rows:
        me = mine.get(m.id)
        recorder = m.created_by == user_id
        out.append(
            MatchOut(
                id=m.id,
                title_id=m.title_id,
                title_name=title_name,
                business_day=m.business_day,
                players=m.players,
                duration_minutes=m.duration_minutes,
                note=m.note if recorder else None,
                recorded_by_me=recorder,
                my_result=me.result if me else "NONE",  # type: ignore[arg-type]
                my_score=me.score if me else None,
                mates=[name(u) for u in others.get(m.id, [])] if recorder else [],
                my_column=me.score_column if me else None,
                has_photo=m.id in photos,
                counted=me is not None and _counted(m.score_detail, me, photo=m.id in photos),
                detail=ScoreDetail.model_validate(m.score_detail) if m.score_detail else None,
                created_at=m.created_at,
            )
        )
    return out


async def mine(session: AsyncSession, user_id: uuid.UUID) -> MyMatches:
    rows = list(
        (
            await session.execute(
                select(GameMatch.id, GameMatch.title_id, GameMatch.score_detail, MatchParticipant)
                .join(MatchParticipant, MatchParticipant.match_id == GameMatch.id)
                .where(
                    MatchParticipant.user_id == user_id,
                    GameMatch.store_id == current_store_id(),
                    GameMatch.deleted_at.is_(None),
                )
                .order_by(GameMatch.created_at.desc())
            )
        ).all()
    )
    counts = Counter(t for _, t, _, _ in rows)
    photos = await match_photos.having(session, [m for m, *_ in rows])
    names = (
        dict(
            (
                await session.execute(
                    select(GameTitle.id, GameTitle.name).where(GameTitle.id.in_(list(counts)))
                )
            ).all()
        )
        if counts
        else {}
    )
    decided = [
        p.result
        for m, _, detail, p in rows
        if p.result != "NONE" and _counted(detail, p, photo=m in photos)
    ]
    wins = sum(1 for r in decided if r == "WIN")
    stats = MatchStats(
        total=len(rows),
        top_titles=[
            TitleCount(title_id=t, name=names.get(t, ""), matches=n)
            for t, n in counts.most_common(TOP_N)
        ],
        decided=len(decided),
        wins=wins,
        win_rate=round(wins / len(decided), 4) if decided else None,
    )
    items = await _outs(session, user_id, [m for m, *_ in rows[:LIST_MAX]])
    return MyMatches(stats=stats, items=items)


async def _participant(
    session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID
) -> tuple[GameMatch, MatchParticipant]:
    row = (
        await session.execute(
            select(GameMatch, MatchParticipant)
            .join(MatchParticipant, MatchParticipant.match_id == GameMatch.id)
            .where(
                GameMatch.id == match_id,
                MatchParticipant.user_id == user_id,
                GameMatch.deleted_at.is_(None),
            )
            .with_for_update(of=MatchParticipant)
        )
    ).first()
    if row is None:
        raise NotFound("GAM_MATCH_NOT_FOUND", "对局不存在")
    return row[0], row[1]


async def set_my_result(
    session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID, data: MyResultIn
) -> MatchOut:
    _, p = await _participant(session, user_id, match_id)
    p.result, p.score = data.result, data.score
    await session.flush()
    (out,) = await _outs(session, user_id, [match_id])
    return out


async def leave(session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID) -> None:
    """记录人：删除整局（软删除）；其他人：把自己移出。"""
    m, p = await _participant(session, user_id, match_id)
    if m.created_by == user_id:
        m.deleted_at = clock.now()
        await match_photos.remove(session, [m.id])
    else:
        await session.delete(p)
    await session.flush()


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销：删除参与记录；他记的对局没有其他参与者就删除，否则记录人置空。"""
    created = list(  # 加锁：和正在上传的照片排队，免得漏删
        await session.scalars(
            select(GameMatch).where(GameMatch.created_by == user_id).with_for_update()
        )
    )
    await match_photos.remove(session, [m.id for m in created])
    await session.execute(delete(MatchParticipant).where(MatchParticipant.user_id == user_id))
    for m in created:
        left = await session.scalar(select(func.count()).where(MatchParticipant.match_id == m.id))
        if left:
            m.created_by = None
        else:
            await session.delete(m)
    await session.flush()
