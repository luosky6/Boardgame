"""想玩清单（S10b，GAM-12）：加入、移除、列表、有货提醒、注销删除。"""

import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import on_commit
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import GameTitle, Wishlist
from app.gam.schemas import WishOut
from app.gam.service.catalog import available_counts
from app.gam.service.settings import get_settings
from app.plt.service import notify

TEMPLATE = "WISHLIST_AVAILABLE"


async def _listed_title(session: AsyncSession, title_id: uuid.UUID) -> GameTitle:
    title = await session.get(GameTitle, title_id)
    if title is None or title.store_id != current_store_id() or not title.listed:
        raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
    return title


async def add(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> None:
    """加入（已在清单里时什么也不做）。加入时就有货的不再提醒。"""
    await _listed_title(session, title_id)
    store_id = current_store_id()
    exists = await session.scalar(
        select(Wishlist.id).where(
            Wishlist.store_id == store_id,
            Wishlist.user_id == user_id,
            Wishlist.title_id == title_id,
        )
    )
    if exists is not None:
        return
    n = await session.scalar(
        select(func.count())
        .select_from(Wishlist)
        .where(Wishlist.store_id == store_id, Wishlist.user_id == user_id)
    )
    limit = (await get_settings(session)).wishlist_max
    if (n or 0) >= limit:
        raise AppError("GAM_WISHLIST_FULL", f"想玩清单最多 {limit} 款", details={"limit": limit})
    available = (await available_counts(session, [title_id])).get(title_id, 0)
    await session.execute(
        insert(Wishlist)
        .values(
            id=new_id(),
            store_id=store_id,
            user_id=user_id,
            title_id=title_id,
            created_at=clock.now(),
            available_notified=available > 0,
        )
        .on_conflict_do_nothing()
    )


async def remove(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> None:
    await session.execute(
        delete(Wishlist).where(
            Wishlist.store_id == current_store_id(),
            Wishlist.user_id == user_id,
            Wishlist.title_id == title_id,
        )
    )


async def contains(session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID) -> bool:
    return (
        await session.scalar(
            select(Wishlist.id).where(
                Wishlist.store_id == current_store_id(),
                Wishlist.user_id == user_id,
                Wishlist.title_id == title_id,
            )
        )
    ) is not None


async def my_wishlist(session: AsyncSession, user_id: uuid.UUID) -> list[WishOut]:
    rows = (
        await session.execute(
            select(Wishlist.title_id, Wishlist.created_at, GameTitle.name, GameTitle.code)
            .join(GameTitle, GameTitle.id == Wishlist.title_id)
            .where(
                Wishlist.store_id == current_store_id(),
                Wishlist.user_id == user_id,
                GameTitle.listed.is_(True),
            )
            .order_by(Wishlist.created_at.desc())
        )
    ).all()
    counts = await available_counts(session, [r.title_id for r in rows])
    return [
        WishOut(
            title_id=r.title_id,
            name=r.name,
            code=r.code,
            available=counts.get(r.title_id, 0),
            added_at=r.created_at,
        )
        for r in rows
    ]


async def remind(session: AsyncSession) -> int:
    """定时扫描：有货且这一轮没提醒过 → 提醒（提交后发送）；没货 → 清除标记。返回提醒条数。"""
    now = clock.now()
    rows = list(
        await session.scalars(
            select(Wishlist)
            .where(Wishlist.store_id == current_store_id())
            .order_by(Wishlist.id)
            .with_for_update(skip_locked=True)
        )
    )
    if not rows:
        return 0
    counts = await available_counts(session, list({r.title_id for r in rows}))
    # 两次提醒至少间隔这么久（防止来回借还时反复打扰）
    gap = timedelta(hours=(await get_settings(session)).wish_remind_hours)
    due: dict[uuid.UUID, list[uuid.UUID]] = {}
    for r in rows:
        available = counts.get(r.title_id, 0) > 0
        if not available:
            r.available_notified = False
        elif not r.available_notified and (r.notified_at is None or now - r.notified_at >= gap):
            r.available_notified = True
            r.notified_at = now
            due.setdefault(r.title_id, []).append(r.user_id)
    if not due:
        return 0
    titles = {
        t.id: t.name
        for t in await session.scalars(select(GameTitle).where(GameTitle.id.in_(list(due))))
    }
    for title_id, users in due.items():
        data = {"title_id": str(title_id), "title_name": titles.get(title_id, "")}

        def _send(users: list[uuid.UUID] = users, data: dict[str, str] = data) -> None:
            notify.send(users, TEMPLATE, data)

        on_commit(session, _send)
    return sum(len(u) for u in due.values())


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销时删除其想玩清单（privacy.md）。"""
    await session.execute(delete(Wishlist).where(Wishlist.user_id == user_id))
