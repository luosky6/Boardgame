"""IAM 给 DAT 的只读接口（S9b spec §5）：只返回允许展示的最少资料。"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.iam.models import ACTIVE, DELETED, AppUser


@dataclass(frozen=True)
class CompanionProfile:
    user_id: uuid.UUID
    nickname: str | None
    avatar_url: str | None


async def companion_profiles(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, CompanionProfile]:
    """开启了"允许出现在别人的同伴列表中"、且未注销的用户；其余不返回（privacy §2）。"""
    if not user_ids:
        return {}
    rows = await session.execute(
        select(AppUser.id, AppUser.nickname, AppUser.avatar_url).where(
            AppUser.id.in_(user_ids),
            AppUser.show_in_companions.is_(True),
            AppUser.status == ACTIVE,
        )
    )
    return {uid: CompanionProfile(uid, nick, avatar) for uid, nick, avatar in rows.all()}


async def deleted_user_ids(session: AsyncSession, user_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """其中已注销的用户（报告任务跳过它们）。"""
    if not user_ids:
        return set()
    rows = await session.scalars(
        select(AppUser.id).where(AppUser.id.in_(user_ids), AppUser.status == DELETED)
    )
    return set(rows)


async def active_user_ids(session: AsyncSession) -> list[uuid.UUID]:
    """未注销的全部用户（S13b 分群）。用户不分门店，按单店 MVP 处理。"""
    return list(await session.scalars(select(AppUser.id).where(AppUser.status == ACTIVE)))


@dataclass(frozen=True)
class UserLabel:
    user_id: uuid.UUID
    code: str
    nickname: str | None


async def user_labels(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, UserLabel]:
    """店员名单展示用：编号和昵称（不含手机号、头像）。"""
    if not user_ids:
        return {}
    rows = await session.execute(
        select(AppUser.id, AppUser.code, AppUser.nickname).where(AppUser.id.in_(user_ids))
    )
    return {u: UserLabel(u, c, n) for u, c, n in rows.all()}
